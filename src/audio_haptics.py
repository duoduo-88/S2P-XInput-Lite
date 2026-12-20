"""Convert Windows system-output audio into LF/HF rumble levels."""

import ctypes
import math
import sys
import time
import threading
from collections import deque, namedtuple
from functools import lru_cache

import numpy as np
from audio_sources import (
    ProcessLoopbackMixer,
    ProcessLoopbackUnsupported,
    parse_source_list,
    process_loopback_supported,
)
from console_i18n import current_language
from console_i18n import localized_print as print


def _tr(zh, en):
    return en if current_language() == "en" else zh


AUDIO_BANDS_HZ = (
    (20.0, 120.0),
    (120.0, 300.0),
    (300.0, 700.0),
    (700.0, 2000.0),
    (2000.0, 4000.0),
    (4000.0, 8000.0),
)

AUDIO_ROUTE_STRENGTH = (1.00, 0.88, 0.60, 0.65, 0.70, 0.75)
AUDIO_BASE_HF_SHARE = (0.00, 0.05, 0.30, 0.65, 0.85, 1.00)
AUDIO_BALANCE_INFLUENCE = (0.00, 0.12, 0.30, 0.30, 0.12, 0.00)


# These compact records are deliberately kept scalar-only.  They make the
# causal DSP stages inspectable in tests without adding a per-hop ndarray or a
# framework around the existing capture loop.
AudioFeatures = namedtuple(
    "AudioFeatures",
    (
        "overall_level max_band_level low_energy mid_energy high_energy "
        "low_ratio mid_ratio high_ratio positive_flux "
        "fast_envelope slow_envelope envelope_contrast peak_level rms_level "
        "crest energy_stability sustain_evidence valid"
    ),
)
TactileFeatures = namedtuple(
    "TactileFeatures", "punch weight sharpness sustain"
)
FeatureState = namedtuple(
    "FeatureState", "fast_envelope slow_envelope stability previous_overall"
)


def _empty_feature_state():
    return FeatureState(0.0, 0.0, 0.0, 0.0)


def _clamp01(value):
    return min(1.0, max(0.0, float(value)))


def _soft_union(*cues):
    """Combine independent 0..1 cues without treating them as amplitudes."""
    remaining = 1.0
    for cue in cues:
        remaining *= 1.0 - _clamp01(cue)
    return 1.0 - remaining


def _route_band_levels(band_levels, lf_hf_balance=0.0):
    """Collapse six audio bands into LF/HF levels with a movable crossover."""
    balance = max(-1.0, min(1.0, float(lf_hf_balance)))
    lf_values = []
    hf_values = []
    for level, strength, base_hf, influence in zip(
        band_levels,
        AUDIO_ROUTE_STRENGTH,
        AUDIO_BASE_HF_SHARE,
        AUDIO_BALANCE_INFLUENCE,
    ):
        hf_share = max(0.0, min(1.0, base_hf + balance * influence))
        lf_values.append(float(level) * strength * (1.0 - hf_share))
        hf_values.append(float(level) * strength * hf_share)
    return (
        min(1.0, max(lf_values, default=0.0)),
        min(1.0, max(hf_values, default=0.0)),
    )


# Frequency-follow pivots, as band indices.  The six bands are roughly
# log-spaced, so the contribution-weighted mean band index is a usable
# pitch axis.  LF pivots between Low and L-Mid (sub-bass lowers, low-mid
# punch raises); HF pivots between H-Mid and High.
LF_TILT_PIVOT = 0.5
LF_TILT_SPAN = 0.5
HF_TILT_PIVOT = 3.5
HF_TILT_SPAN = 1.5
# Contribution below this slows the tilt follower proportionally, so
# gate-level noise cannot swing the frequency and a release tail keeps the
# pitch of the sound that produced it.
TILT_PRESENCE = 0.05
# Slower than the amplitude attack so the pitch moves as texture, not jitter.
TILT_FOLLOW_SECONDS = 0.060
# A sharp hit may lift the pitch this fast; ordinary spectral movement keeps
# TILT_FOLLOW_SECONDS, so the fast rise cannot turn into an upward peak hold.
TILT_RISE_SECONDS = 0.012
# Falling back is slower, so a hit is felt as a crisp high flick that settles.
TILT_FALL_SECONDS = 0.100

# Texture follow.  Spectral position alone only tracks pitch; the felt
# character of a sound also depends on how it moves.  Short, sharp hits raise
# the frequency.  A decaying sound lowers it, the way a struck object or an
# explosion tail loses its high partials first and turns duller as it rings
# out.  Sound that is faint for the current scene lowers it, and a long steady
# sound lowers it slightly.  The result is an offset in tilt units added to
# the weighted spectral tilt.
TEXTURE_SPECTRAL_WEIGHT = 0.60
TEXTURE_TRANSIENT_RAISE = 0.70
TEXTURE_DECAY_DROP = 0.60
TEXTURE_QUIET_DROP = 0.45
# Kept small: a steady engine or rain keeps its pitch instead of sinking.
TEXTURE_SUSTAIN_DROP = 0.20
# How long the raise from one hit lingers before it has mostly faded.
TRANSIENT_HOLD_SECONDS = 0.120
# Decay is how far the 5 ms envelope sits under the 80 ms one, relative to
# the 80 ms one.  An exponential ring-out with time constant T reads about
# 0.08 s / T, so 0.35 (a ~230 ms ring-out) is a full decay.  The signed value
# is smoothed before clamping, so envelope jitter on steady noise averages to
# zero instead of reading as a constant slight decay.
TEXTURE_DECAY_FULL = 0.35
TEXTURE_DECAY_SMOOTH_SECONDS = 0.030
# Loudness is judged against a slowly adapting reference of recent loudness,
# not an absolute level, so Windows volume or a uniformly quiet scene does
# not mark everything as faint.  The reference rises over about a second and
# falls over about three, so sound right after an explosion reads as faint.
LOUDNESS_REF_RISE_SECONDS = 1.0
LOUDNESS_REF_FALL_SECONDS = 3.0
# The reference never drops below this absolute level, so sound barely above
# the noise gate still counts as faint even after a long quiet stretch.
LOUDNESS_REF_FLOOR = 0.020
# Slow envelope / reference: fully faint at or below ~-14 dB, full at ~-3 dB.
TEXTURE_QUIET_RATIO = 0.20
TEXTURE_LOUD_RATIO = 0.70
# A steady sound reaches the full sustain drop after this long; an onset
# restarts the clock, and the drop fades this fast once the sound stops being
# steady.
SUSTAIN_BUILD_SECONDS = 0.80
SUSTAIN_RELEASE_SECONDS = 0.250
SUSTAIN_ONSET_PUNCH = 0.35
SUSTAIN_MIN_EVIDENCE = 0.30
# A valid (above-gate) sound always moves the tilt at least this fast, so a
# faint sound can actually pull the frequency down instead of freezing it.
TEXTURE_VALID_PRESENCE = 0.50

# Repeated hits.  A bass line, a drum pattern or automatic fire hits again
# every few hundred ms.  Each hit raised the pitch and each ring-out lowered
# it, so a held bass line swung the frequency up and down on every note and
# felt like random shaking.  Hit activity is the punch averaged over about
# a second; once hits keep coming the hit raise and the decay drop shrink,
# so a repeating pattern keeps a steady pitch while a lone hit still flicks
# high and rings down.  Busy music averages 0.10-0.20, a lone hit about
# 0.01, and fire at ten shots a second about 0.06.
REPEAT_ACTIVITY_SECONDS = 1.0
# Activity where the damping starts and where it is full.
REPEAT_ACTIVITY = (0.03, 0.10)
# Share of the hit raise, decay drop and sustain drop kept for a steady
# pattern.
REPEAT_TEXTURE_KEEP = 0.30
# A steady pattern also follows the spectrum this many times slower, so the
# mix shifting under each note does not jitter the pitch either.
REPEAT_TILT_SLOWDOWN = 3.0

TextureState = namedtuple(
    "TextureState", "transient sustain_age decay loudness_ref activity"
)


def _empty_texture_state():
    return TextureState(0.0, 0.0, 0.0, 0.0, 0.0)


def _smoothstep(value):
    value = _clamp01(value)
    return value * value * (3.0 - 2.0 * value)


def _channel_tilts(band_energies, lf_hf_balance=0.0):
    """Return ``(lf_tilt, lf_presence, hf_tilt, hf_presence)``.

    Tilts are -1..1 spectral positions of the bands feeding LF and HF;
    presence is 0..1 evidence that a channel has enough energy to trust it.
    Each band contributes with the same strength and LF/HF share that
    ``_route_band_levels`` uses for amplitudes, so the tilt describes the
    sound actually driving each actuator rather than the whole spectrum.
    """
    balance = max(-1.0, min(1.0, float(lf_hf_balance)))
    lf_total = lf_moment = hf_total = hf_moment = 0.0
    for index, (energy, strength, base_hf, influence) in enumerate(zip(
        band_energies,
        AUDIO_ROUTE_STRENGTH,
        AUDIO_BASE_HF_SHARE,
        AUDIO_BALANCE_INFLUENCE,
    )):
        hf_share = max(0.0, min(1.0, base_hf + balance * influence))
        weighted = max(0.0, float(energy)) * strength
        lf_part = weighted * (1.0 - hf_share)
        hf_part = weighted * hf_share
        lf_total += lf_part
        lf_moment += lf_part * index
        hf_total += hf_part
        hf_moment += hf_part * index

    def tilt(total, moment, pivot, span):
        if total <= 1e-9:
            return 0.0, 0.0
        centred = (moment / total - pivot) / span
        return max(-1.0, min(1.0, centred)), _clamp01(total / TILT_PRESENCE)

    return (
        *tilt(lf_total, lf_moment, LF_TILT_PIVOT, LF_TILT_SPAN),
        *tilt(hf_total, hf_moment, HF_TILT_PIVOT, HF_TILT_SPAN),
    )


def _follow_tilt(current, target, presence, block_seconds, urgency=0.0):
    """Move toward ``target`` at a rate scaled by channel presence.

    Rising uses TILT_FOLLOW_SECONDS, sped up toward TILT_RISE_SECONDS by the
    0..1 ``urgency`` of a transient; falling uses TILT_FALL_SECONDS.
    """
    if target > current:
        seconds = TILT_FOLLOW_SECONDS + (
            TILT_RISE_SECONDS - TILT_FOLLOW_SECONDS
        ) * _clamp01(urgency)
    else:
        seconds = TILT_FALL_SECONDS
    coefficient = 1.0 - math.exp(-float(block_seconds) / seconds)
    return current + (target - current) * coefficient * _clamp01(presence)


def _texture_offset(features, tactile, texture_state, block_seconds):
    """Return ``(offset, next_state)`` from how the sound is moving.

    ``offset`` is in tilt units: a hit raises it; a decaying sound, a sound
    faint for the current scene, or a sound that has stayed steady for a
    while lowers it.
    """
    block_seconds = max(0.0, float(block_seconds))
    transient_decay = math.exp(-block_seconds / TRANSIENT_HOLD_SECONDS)
    sustain_decay = math.exp(-block_seconds / SUSTAIN_RELEASE_SECONDS)
    slow = features.slow_envelope if features.valid else 0.0
    loudness_ref = _follow_feature_envelope(
        texture_state.loudness_ref,
        slow,
        block_seconds,
        LOUDNESS_REF_RISE_SECONDS
        if slow > texture_state.loudness_ref else LOUDNESS_REF_FALL_SECONDS,
    )
    punch = _clamp01(tactile.punch) if features.valid else 0.0
    activity = _follow_feature_envelope(
        texture_state.activity, punch, block_seconds,
        REPEAT_ACTIVITY_SECONDS,
    )
    if not features.valid:
        # Silence carries no texture; the caller holds the tilt itself.
        return 0.0, TextureState(
            texture_state.transient * transient_decay,
            texture_state.sustain_age * sustain_decay,
            texture_state.decay * transient_decay,
            loudness_ref,
            activity,
        )

    signed_decay = (slow - features.fast_envelope) / max(1e-6, slow)
    decay = _follow_feature_envelope(
        texture_state.decay,
        max(-1.0, min(1.0, signed_decay)),
        block_seconds,
        TEXTURE_DECAY_SMOOTH_SECONDS,
    )

    transient = max(punch, texture_state.transient * transient_decay)
    repeating = _repeating(activity)
    movement = 1.0 - (1.0 - REPEAT_TEXTURE_KEEP) * repeating
    age = texture_state.sustain_age
    if punch >= SUSTAIN_ONSET_PUNCH:
        age *= math.exp(-block_seconds / TILT_RISE_SECONDS)
    elif features.sustain_evidence >= SUSTAIN_MIN_EVIDENCE:
        age = min(1.0, age + block_seconds / SUSTAIN_BUILD_SECONDS)
    else:
        age *= sustain_decay

    ratio = slow / max(LOUDNESS_REF_FLOOR, loudness_ref)
    loud = _smoothstep(
        (ratio - TEXTURE_QUIET_RATIO)
        / (TEXTURE_LOUD_RATIO - TEXTURE_QUIET_RATIO)
    )
    decaying = _clamp01(decay / TEXTURE_DECAY_FULL)
    # The slow envelope reads an isolated click as faint, so a hit overrides
    # the quiet drop: faintness only lowers continuous sound.
    offset = (
        movement * (
            TEXTURE_TRANSIENT_RAISE * transient
            - TEXTURE_DECAY_DROP * decaying
            - TEXTURE_SUSTAIN_DROP * age
        )
        - TEXTURE_QUIET_DROP * (1.0 - loud) * (1.0 - transient)
    )
    return offset, TextureState(transient, age, decay, loudness_ref, activity)


def _repeating(activity):
    """Return 0..1, how much the hits form a steady pattern."""
    return _smoothstep(
        (float(activity) - REPEAT_ACTIVITY[0])
        / (REPEAT_ACTIVITY[1] - REPEAT_ACTIVITY[0])
    )


def _texture_tilt(spectral_tilt, offset):
    """Combine a -1..1 spectral tilt with a texture offset."""
    return max(-1.0, min(
        1.0, TEXTURE_SPECTRAL_WEIGHT * float(spectral_tilt) + float(offset)
    ))


def _follow_feature_envelope(current, target, block_seconds, time_constant):
    """One-pole follower used only by the audio feature detector."""
    duration = max(1e-6, float(time_constant), float(block_seconds))
    coefficient = 1.0 - math.exp(-float(block_seconds) / duration)
    return current + (target - current) * coefficient


def _extract_audio_features(
    feature_levels,
    previous_feature_levels,
    feature_state,
    block_seconds,
    analysis_seconds,
    *,
    band_energies=None,
    hop_rms=None,
    peak_level=None,
):
    """Layer A: derive causal, normalized audio structure from one hop.

    ``feature_levels`` are independent of master Strength; production routing
    remains on its own user-facing band-level path.  ``band_energies`` are
    optional gate-and-gain-adjusted, pre-clamp energies used only for spectral
    ratios, avoiding saturated levels as a false energy measurement.
    """
    current = tuple(_clamp01(level) for level in feature_levels)
    previous = tuple(_clamp01(level) for level in previous_feature_levels)
    if len(previous) != len(current):
        previous = (0.0,) * len(current)
    if band_energies is None or len(band_energies) != len(current):
        energies = current
    else:
        energies = tuple(max(0.0, float(value)) for value in band_energies)

    overall = math.sqrt(
        sum(level * level for level in current) / max(1, len(current))
    )
    max_band = max(current, default=0.0)
    # A level below this floor is either gated production input or synthetic
    # floating noise.  It must not acquire ratios or a huge normalized flux.
    valid = overall >= 0.004 and max_band >= 0.006
    if not valid:
        zeros = (0.0,) * 3
        return (
            AudioFeatures(
                0.0, 0.0, *zeros, *zeros, 0.0, 0.0, 0.0, 0.0,
                0.0, 0.0, 0.0, 0.0, 0.0, False,
            ),
            _empty_feature_state(),
        )

    low_energy = energies[0] + energies[1] if len(energies) >= 2 else 0.0
    mid_energy = energies[2] + energies[3] if len(energies) >= 4 else 0.0
    high_energy = energies[4] + energies[5] if len(energies) >= 6 else 0.0
    energy_total = low_energy + mid_energy + high_energy
    if energy_total <= 1e-9:
        low_ratio = mid_ratio = high_ratio = 0.0
    else:
        low_ratio = low_energy / energy_total
        mid_ratio = mid_energy / energy_total
        high_ratio = high_energy / energy_total

    positive_delta = tuple(
        max(0.0, level - old) for level, old in zip(current, previous)
    )
    # The 0.06 denominator floor prevents a tiny gated-near signal from
    # becoming a full-scale onset purely through division.  A 0.60 band rise
    # is still near full-scale, as verified by the synthetic attack tests.
    flux_denominator = max(0.06, overall)
    positive_flux = min(
        1.0,
        math.sqrt(sum(delta * delta for delta in positive_delta) / len(current))
        / flux_denominator,
    )

    fast = _follow_feature_envelope(
        feature_state.fast_envelope,
        overall,
        block_seconds,
        max(0.005, block_seconds),
    )
    # Four 20 ms analysis windows gives an 80 ms sustained-body follower.
    slow = _follow_feature_envelope(
        feature_state.slow_envelope,
        overall,
        block_seconds,
        max(0.060, min(0.120, analysis_seconds * 4.0)),
    )
    envelope_contrast = max(0.0, fast - slow) / max(1e-6, fast)

    variation = abs(overall - feature_state.previous_overall) / max(
        0.05, overall, feature_state.previous_overall
    )
    instant_stability = 1.0 - min(1.0, variation / 0.35)
    stability = _follow_feature_envelope(
        feature_state.stability,
        instant_stability,
        block_seconds,
        0.020,
    )

    rms_level = overall if hop_rms is None else max(0.0, float(hop_rms))
    peak = rms_level if peak_level is None else max(0.0, float(peak_level))
    crest_linear = peak / max(1e-5, rms_level)
    # A continuous sine is ~1.41 and maps near zero.  A pulse occupying at
    # most 1/16 of a hop is >=4 and maps to one; both anchor cases are tested.
    crest = _clamp01((crest_linear - 1.2) / (4.0 - 1.2))

    onset = _soft_union(positive_flux, envelope_contrast)
    slow_body = _clamp01(slow / 0.12)
    sustain_evidence = slow_body * stability * (1.0 - onset)
    state = FeatureState(fast, slow, stability, overall)
    return (
        AudioFeatures(
            overall, max_band, low_energy, mid_energy, high_energy,
            low_ratio, mid_ratio, high_ratio, positive_flux,
            fast, slow, envelope_contrast, peak, rms_level, crest, stability,
            sustain_evidence, True,
        ),
        state,
    )


def _derive_tactile_features(features):
    """Layer B: turn audio structure into bounded tactile responsibilities."""
    if not features.valid:
        return TactileFeatures(0.0, 0.0, 0.0, 0.0)

    level_presence = _clamp01(features.overall_level / 0.08)
    onset = _soft_union(features.positive_flux, features.envelope_contrast)
    # Crest is evidence only when a real onset and meaningful level agree.
    crest_onset = features.crest * level_presence * onset
    punch = _soft_union(
        features.positive_flux,
        features.envelope_contrast,
        crest_onset,
    ) * level_presence

    low_presence = _clamp01(features.low_energy / 0.12)
    # Impacts get a little body evidence; sustained energy earns most weight.
    body_factor = _soft_union(0.24 * punch, features.sustain_evidence)
    weight = low_presence * features.low_ratio * body_factor

    high_presence = _clamp01(features.high_energy / 0.12)
    sharpness = high_presence * features.high_ratio * onset
    return TactileFeatures(punch, weight, sharpness, features.sustain_evidence)


def _dsp_v2_targets(
    band_levels,
    previous_band_levels,
    lf_hf_balance,
    feature_state,
    block_seconds,
    analysis_seconds,
    *,
    feature_levels=None,
    previous_feature_levels=None,
    band_energies=None,
    hop_rms=None,
    peak_level=None,
):
    """Layer C: preserve baseline routing and add bounded onset contrast."""
    analysis_levels = band_levels if feature_levels is None else feature_levels
    analysis_previous = (
        previous_band_levels
        if previous_feature_levels is None
        else previous_feature_levels
    )
    features, next_state = _extract_audio_features(
        analysis_levels,
        analysis_previous,
        feature_state,
        block_seconds,
        analysis_seconds,
        band_energies=band_energies,
        hop_rms=hop_rms,
        peak_level=peak_level,
    )
    if not features.valid:
        return 0.0, 0.0, next_state, features, _derive_tactile_features(features)

    current = tuple(_clamp01(level) for level in band_levels)
    previous = tuple(_clamp01(level) for level in previous_band_levels)
    if len(previous) != len(current):
        previous = (0.0,) * len(current)
    positive_delta = tuple(
        max(0.0, level - old) for level, old in zip(current, previous)
    )
    tactile = _derive_tactile_features(features)
    base_lf, base_hf = _route_band_levels(current, lf_hf_balance)
    impact_lf, impact_hf = _route_band_levels(positive_delta, lf_hf_balance)

    # Weight only makes the already-routed LF body slightly more resilient;
    # Punch/Sharpness govern transient contrast, so features do not add as
    # independent output amplitudes.
    lf_body = min(1.0, base_lf * (1.0 + 0.08 * tactile.weight * (1.0 - base_lf)))
    lf_attack = impact_lf * tactile.punch * (0.65 + 0.35 * tactile.weight)
    hf_attack = impact_hf * tactile.punch * (0.55 + 0.45 * tactile.sharpness)
    # Strategy A: transient contrast consumes only unused headroom.  The
    # sustained baseline never pumps downward during an attack.
    lf_target = min(1.0, lf_body + (1.0 - lf_body) * lf_attack)
    hf_target = min(1.0, base_hf + (1.0 - base_hf) * hf_attack)
    return lf_target, hf_target, next_state, features, tactile


# HF Rhythm.  HF follows the absolute level of the mid and high bands, but
# music keeps most of its energy in the bass: a strummed or plucked
# instrument over a bass drone is 10-20 dB quieter than the drone, so even
# the top band gains leave HF at a few percent and the beat is lost under LF.
# HF Rhythm adds a short HF pulse on each sharp attack in the mid and high
# bands, with a fixed extra gain of its own.
#
# An attack is a jump of the combined Mid-Ultra level within one analysis
# window (20 ms) over the lowest level in it.  A strum, pluck or drum gets
# there that fast; a crescendo, a held note swelling, vibrato and bow
# changes rise far slower and are not attacks.  The bands are read combined,
# so a melody moving from band to band keeps the level steady and its note
# changes are not attacks either.
#
# The gain is fixed and follows Strength, like the rest of audio rumble, and
# is never adapted to recent loudness: quiet music stays light.
HF_RHYTHM_BANDS = slice(2, 6)
# Gate-adjusted mid/high level times Strength that gives a full pulse.  At
# the Audio profile's Strength a loud strum (about -17 dBFS) is full; one
# 6 dB quieter is about a third.
HF_RHYTHM_GAIN = 30.0
# The attack must happen within this many hops (one 20 ms analysis window).
HF_RHYTHM_ATTACK_HOPS = 4
# Rise over the lowest level in that window, as a share of the current
# level, where an attack starts to count and where it is full.  An attack
# out of silence reads 1.0.
HF_RHYTHM_JUMP = (0.35, 0.70)
# How long the felt pulse of one attack lasts.
HF_RHYTHM_PULSE_SECONDS = 0.060
# How far a full pulse at the slider's top pushes HF toward its ceiling.
# HF is sharper to the hand than LF: a push of about 0.15 sits level with
# the bass rumble, and 0.40 already feels stronger than it, so the slider
# spans 0-0.40 and its middle lands near the natural setting.
HF_RHYTHM_MAX_PUSH = 0.40

HFRhythmState = namedtuple("HFRhythmState", "history pulse")


def _empty_hf_rhythm_state():
    return HFRhythmState((), 0.0)


def _hf_rhythm_level(energies, state, block_seconds, strength):
    """Return the 0..1 HF pulse for sharp mid/high attacks."""
    block_seconds = max(0.0, float(block_seconds))
    level = math.sqrt(sum(
        max(0.0, float(value)) ** 2 for value in energies[HF_RHYTHM_BANDS]
    ))
    lowest = min(state.history, default=0.0)
    jump = (level - lowest) / level if level > 0.0 else 0.0
    start, full = HF_RHYTHM_JUMP
    attack = _smoothstep((jump - start) / (full - start)) * min(
        1.0, level * HF_RHYTHM_GAIN * max(0.0, float(strength))
    )
    pulse = max(attack, state.pulse * math.exp(
        -block_seconds / HF_RHYTHM_PULSE_SECONDS
    ))
    history = (state.history + (level,))[-HF_RHYTHM_ATTACK_HOPS:]
    return pulse, HFRhythmState(history, pulse)


# Voice Suppression.  Dialogue sits on the same bands as tactile body: voice
# fundamentals (~85-255 Hz) fall in L-Mid, which routes almost entirely to LF,
# so speech becomes a constant hum and leaves no headroom for the impacts that
# follow it.  Band gains cannot separate the two, because punches and hits
# share those frequencies.  Voice is instead recognised by structure: voiced
# speech is a harmonic series (a strong autocorrelation peak at its pitch
# period) with almost no sub-bass, while explosions and hits are noise-like
# and carry their energy below 70 Hz.
VOICE_WINDOW_SECONDS = 0.040
VOICE_PITCH_HZ = (75.0, 400.0)
# Harmonics above the fundamental still repeat at the pitch period, so the
# autocorrelation is taken over this band.  Leaving out the sub-bass keeps a
# narrow-band rumble (which looks periodic on its own) from reading as voice.
VOICE_HARMONIC_HZ = (150.0, 1500.0)
# Voiced speech keeps nearly all of its energy in this band (a low male
# fundamental reaches down to ~85 Hz).  Explosions spread into the sub-bass
# and metal clangs, blades and gunshots sit far above or below it, so a low
# share means the sound is not dialogue even when it is pitched, as a ringing
# sword is.  A higher top edge catches more of a bright voice but starts to
# count a sword's lowest partials as speech.
VOICE_FOCUS_HZ = (80.0, 1200.0)
VOICE_TOTAL_HZ = (20.0, 8000.0)
VOICE_FOCUS_FLOOR = 0.50
VOICE_FOCUS_FULL = 0.85
VOICE_HARMONIC_FLOOR = 0.40
VOICE_HARMONIC_FULL = 0.70
# Harmonicity rises at once and holds across the short unvoiced consonants
# and gaps between syllables.
VOICE_RELEASE_SECONDS = 0.150
# Focus holds only across a plosive or sibilant, whose energy briefly leaves
# the voice band.  A sword or blade that rings for longer moves the energy
# out for good, so the cut lifts within this time.
VOICE_FOCUS_RELEASE_SECONDS = 0.040
# The 40 ms voice window recognises a syllable 5-15 ms after its energy
# reaches the 20 ms band analysis, so every sentence onset would thump
# before the cut lands.  While suppression is on, the levels are delayed
# by this much so the cut is decided with the syllable already in view.
VOICE_LOOKAHEAD_SECONDS = 0.015
# An unpitched jump this far above the recent level is an impact, not a
# consonant, so the held voice evidence is dropped at once instead of
# cutting the punch that interrupts a sentence.
VOICE_IMPACT_RATIO = 2.5
VOICE_IMPACT_HARMONICITY = 0.30
VOICE_ENERGY_SECONDS = 0.200
# How much each band is cut at full voice evidence and full suppression.
# High bands keep most of their level: sibilance is quiet in rumble, and
# gunshots and debris live there.
VOICE_BAND_WEIGHTS = (1.00, 1.00, 1.00, 0.90, 0.85, 0.60)
# Only the centre of the stereo image is cut.  Lead vocals and dialogue are
# mixed identically into both channels, while guitars, keys and most effects
# are panned or spread.  Cutting whole bands also took the instruments under
# a singer with it, and the bass with the Low band (a third of LF in a song).
# Per FFT bin, spread = |L - R| / (|L| + |R|): at or below the first value
# the bin counts as centre and is cut in full, at or above the second it is
# kept in full.  A source panned 80/60 reads about 0.14.  A mono endpoint
# has no spread, so everything in the voice's range is cut as before.  Bins
# below the voice band (VOICE_FOCUS_HZ) are never cut: the kick and the bass
# line live there, not the voice.
VOICE_CENTRE_SPREAD = (0.10, 0.40)
# The Low band's top (80-120 Hz) holds a low voice's fundamental, but in a
# song it holds the bass guitar's notes too, also mixed to the centre.  It
# is cut only while the sound above it is close to mono (side power below
# this share of the middle's): mono video still loses a deep voice's hum,
# while a stereo mix keeps its bass line.
VOICE_LOW_MONO_SIDE_SHARE = 0.05
# A sound louder than this multiple of the tracked voice level keeps the
# excess, so impacts under dialogue still come through.  Speech level varies
# from syllable to syllable; the margin keeps a stressed syllable from
# poking out as rumble.
VOICE_HEADROOM = 1.5
# Instant voice evidence above this counts as a voiced frame for tracking.
VOICE_PROFILE_VOICED = 0.5
VOICE_PROFILE_ATTACK_SECONDS = 0.010
VOICE_PROFILE_RELEASE_SECONDS = 0.300


@lru_cache(maxsize=8)
def _voice_plan(sample_count, sample_rate):
    """Cache the window, masks and lag range used by ``_voice_cues``."""
    window = np.hanning(sample_count).astype(np.float32)
    nfft = 1 << int(math.ceil(math.log2(max(2, 2 * sample_count))))
    frequencies = np.fft.rfftfreq(nfft, 1.0 / float(sample_rate))

    def band(low_hz, high_hz):
        mask = (frequencies >= low_hz) & (frequencies < high_hz)
        mask.setflags(write=False)
        return mask

    # Dividing by the window's own autocorrelation removes the taper's
    # bias toward short lags (Boersma's normalisation).
    window_spectrum = np.fft.rfft(window, nfft)
    window_autocorr = np.fft.irfft(np.abs(window_spectrum) ** 2, nfft)
    window_autocorr = window_autocorr[:sample_count] / window_autocorr[0]
    lag_low = max(1, int(sample_rate / VOICE_PITCH_HZ[1]))
    lag_high = min(
        sample_count // 2, int(math.ceil(sample_rate / VOICE_PITCH_HZ[0]))
    )
    lag_correction = np.maximum(
        window_autocorr[lag_low:lag_high + 1], 0.05
    ).astype(np.float64)
    window.setflags(write=False)
    lag_correction.setflags(write=False)
    return (
        window, nfft,
        band(*VOICE_HARMONIC_HZ), band(*VOICE_FOCUS_HZ), band(*VOICE_TOTAL_HZ),
        lag_low, lag_high, lag_correction,
    )


def _voice_cues(samples, sample_rate):
    """Return ``(harmonicity, focus, energy)`` for one mono window.

    ``harmonicity`` is 0..1 evidence of a pitched harmonic series in the voice
    range; ``focus`` is 0..1 evidence that the energy sits where voiced speech
    keeps it; ``energy`` is the window's 20 Hz-8 kHz power, used only as a
    relative loudness reference.
    """
    data = np.asarray(samples, dtype=np.float32)
    sample_count = int(data.size)
    if sample_count < 64 or sample_rate <= 0:
        return 0.0, 0.0, 0.0
    (
        window, nfft, harmonic_mask, focus_mask, total_mask,
        lag_low, lag_high, lag_correction,
    ) = _voice_plan(sample_count, float(sample_rate))
    if lag_high <= lag_low:
        return 0.0, 0.0, 0.0
    spectrum = np.fft.rfft((data - float(np.mean(data))) * window, nfft)
    power = spectrum.real * spectrum.real + spectrum.imag * spectrum.imag
    total = float(np.sum(power[total_mask]))
    if total <= 1e-12:
        return 0.0, 0.0, 0.0
    share = float(np.sum(power[focus_mask])) / total
    focus = _clamp01(
        (share - VOICE_FOCUS_FLOOR) / (VOICE_FOCUS_FULL - VOICE_FOCUS_FLOOR)
    )
    autocorr = np.fft.irfft(np.where(harmonic_mask, power, 0.0), nfft)
    if autocorr[0] <= 1e-12:
        return 0.0, focus, total
    normalized = autocorr[lag_low:lag_high + 1] / autocorr[0] / lag_correction
    peak = float(np.max(normalized))
    harmonicity = _clamp01(
        (peak - VOICE_HARMONIC_FLOOR)
        / (VOICE_HARMONIC_FULL - VOICE_HARMONIC_FLOOR)
    )
    return harmonicity, focus, total


def _hold_voice_cue(held, cue, block_seconds, release_seconds):
    """Rise to a voice cue at once and release it over ``release_seconds``."""
    if cue >= held:
        return cue
    return _follow_feature_envelope(held, cue, block_seconds, release_seconds)


def _voice_band_gains(voice, amount):
    """Per-band multipliers for 0..1 voice evidence and suppression amount."""
    cut = _clamp01(voice) * _clamp01(amount)
    return tuple(1.0 - cut * weight for weight in VOICE_BAND_WEIGHTS)


def _follow_voice_profile(profile, levels, voiced, block_seconds):
    """Track each band's level while voice is present.

    The profile rises quickly to a voiced level and falls slowly, so it
    bridges the gaps between syllables and still describes the speaker.
    """
    target_scale = 1.0 if voiced >= VOICE_PROFILE_VOICED else 0.0
    result = []
    for current, level in zip(profile, levels):
        target = float(level) * target_scale
        result.append(_follow_feature_envelope(
            current,
            target,
            block_seconds,
            VOICE_PROFILE_ATTACK_SECONDS
            if target > current
            else VOICE_PROFILE_RELEASE_SECONDS,
        ))
    return tuple(result)


def _suppress_voice(levels, gains, profile, free_levels=None):
    """Cut voice while keeping whatever rises above the speaker's level.

    ``free_levels`` are the same bands without the centre of the stereo
    image (see ``_voice_free_ratios``); only the difference between the two
    is cut.  Without them the whole level is cut.  A punch or explosion under
    dialogue is louder than the voice, so the part above ``VOICE_HEADROOM``
    times the tracked voice level passes even while the voice cut is active.
    """
    if free_levels is None:
        free_levels = (0.0,) * len(levels)
    return tuple(
        max(
            0.0,
            min(free, level) + (level - min(free, level)) * gain,
            level - VOICE_HEADROOM * voice * weight,
        )
        for level, gain, voice, weight, free in zip(
            levels, gains, profile, VOICE_BAND_WEIGHTS, free_levels
        )
    )


# Channels after front left/right that carry no side, by channel count, in
# the Windows speaker order.  3.0/2.1 and 4.1/5.0 have one centre or LFE
# channel; quad (FL FR BL BR) has none, so its rear pair keeps its sides;
# 6.1 adds a back centre to 5.1's centre and LFE.
_SHARED_CHANNELS = {3: (2,), 4: (), 5: (2,), 6: (2, 3), 7: (2, 3, 4), 8: (2, 3)}


def _stereo_pair(samples):
    """Return ``(frames, 2)`` left/right for any channel layout.

    Mono is copied to both sides.  Centre, LFE and back-centre channels go
    to both sides and the side and rear pairs to their side, so dialogue on
    the centre channel reads as centre and a sound panned to the rear left
    still reads as left.
    """
    data = np.asarray(samples, dtype=np.float32)
    if data.ndim == 1:
        data = data[:, None]
    channel_count = int(data.shape[1])
    if channel_count == 1:
        return np.repeat(data, 2, axis=1)
    if channel_count == 2:
        return data
    left = data[:, 0].copy()
    right = data[:, 1].copy()
    shared_channels = _SHARED_CHANNELS.get(channel_count, (2, 3))
    if shared_channels:
        shared = np.sum(data[:, list(shared_channels)], axis=1) * 0.7
        left += shared
        right += shared
    sided = [
        index for index in range(2, channel_count)
        if index not in shared_channels
    ]
    for position, index in enumerate(sided):
        if position % 2 == 0:
            left += data[:, index]
        else:
            right += data[:, index]
    return np.stack((left, right), axis=1)


def _voice_free_ratios(stereo, sample_rate, low_samples=None):
    """Per band, the RMS share left after cutting the stereo centre.

    ``stereo`` is the ``(frames, 2)`` analysis window; ``low_samples`` is the
    hearing-weighted mono copy the Low band is read from.  Returns 0..1 RMS
    multipliers, 1.0 for a silent band.
    """
    data = np.asarray(stereo, dtype=np.float32)
    sample_count = int(data.shape[0])
    if sample_count < 8 or sample_rate <= 0:
        return (1.0,) * len(AUDIO_BANDS_HZ)
    window, _denominator, band_bins = _spectral_plan(
        sample_count, float(sample_rate)
    )
    left = np.fft.rfft(data[:, 0] * window)
    right = np.fft.rfft(data[:, 1] * window)
    middle = 0.5 * (left + right)
    power = middle.real * middle.real + middle.imag * middle.imag
    difference = 0.5 * (left - right)
    spread = np.abs(left - right) / np.maximum(
        np.abs(left) + np.abs(right), 1e-12
    )
    centre, side = VOICE_CENTRE_SPREAD
    keep = np.clip((spread - centre) / (side - centre), 0.0, 1.0)
    below_voice = int(math.ceil(
        VOICE_FOCUS_HZ[0] * sample_count / float(sample_rate)
    ))
    keep[:below_voice] = 1.0
    low_start, low_stop = band_bins[0]
    above_low = slice(low_stop, None)
    middle_above = float(np.sum(power[above_low]))
    side_above = float(np.sum(
        difference.real[above_low] ** 2 + difference.imag[above_low] ** 2
    ))
    width = (
        _clamp01(side_above / (VOICE_LOW_MONO_SIDE_SHARE * middle_above))
        if middle_above > 1e-20 else 0.0
    )
    keep[low_start:low_stop] = np.maximum(keep[low_start:low_stop], width)
    if low_samples is not None and len(low_samples) == sample_count:
        low = np.fft.rfft(np.asarray(low_samples, dtype=np.float32) * window)
        low_power = low.real * low.real + low.imag * low.imag
    else:
        low_power = power
    ratios = []
    for index, (start, stop) in enumerate(band_bins):
        source = low_power if index == 0 else power
        total = float(np.sum(source[start:stop]))
        if total <= 1e-20:
            ratios.append(1.0)
            continue
        kept = float(np.sum(source[start:stop] * keep[start:stop]))
        ratios.append(math.sqrt(min(1.0, max(0.0, kept / total))))
    return tuple(ratios)


def _downmix(samples):
    """Sum channels in amplitude and reference the result to stereo.

    Stereo keeps the original ``(L + R) / 2`` downmix exactly, so wide or
    uncorrelated stereo sound does not read louder than before.  A 5.1/7.1
    endpoint carrying stereo content matches a stereo endpoint instead of
    being divided by its silent channels, and LFE-only content reads like
    a single stereo channel.
    """
    data = np.asarray(samples, dtype=np.float32)
    if data.ndim == 1:
        return data
    channel_count = max(1, int(data.shape[1]))
    return np.sum(data, axis=1) / float(min(channel_count, 2))


def _spectral_band_rms(samples, sample_rate, low_samples=None):
    """Return low-latency, window-corrected RMS for the six bands.

    ``samples`` is either mono ``(frames,)`` or ``(frames, channels)``,
    which is downmixed by ``_downmix``.  ``low_samples``, when given, is a
    mono copy of the same window that the Low band is read from instead
    (the hearing-weighted stream, see ``_LowHearingFilter``).
    """
    mono = _downmix(samples)
    sample_count = int(mono.size)
    if sample_count < 8 or sample_rate <= 0:
        return (0.0,) * len(AUDIO_BANDS_HZ)
    window, denominator, band_bins = _spectral_plan(
        sample_count, float(sample_rate)
    )
    power = np.abs(np.fft.rfft(mono * window)) ** 2
    if low_samples is not None and len(low_samples) == sample_count:
        low_power = np.abs(np.fft.rfft(
            np.asarray(low_samples, dtype=np.float32) * window
        )) ** 2
    else:
        low_power = power
    levels = []
    for index, (start, stop) in enumerate(band_bins):
        source = low_power if index == 0 else power
        band_power = float(np.sum(source[start:stop]))
        levels.append(math.sqrt(max(0.0, 2.0 * band_power / denominator)))
    return tuple(levels)


# Low-band hearing weight.  Mastered music often carries a sub-bass line at
# 40-60 Hz as its loudest component, louder than everything above 300 Hz,
# yet the ear barely hears it: at ordinary listening levels 50 Hz needs
# about 7 dB more than 100 Hz to sound as loud, 40 Hz about 10 dB, and small
# speakers and headphones reproduce it weakly.  Read unweighted, such a line
# keeps LF rumbling hard through passages that sound light.  The Low band is
# therefore read through a second-order Butterworth high-pass at this
# corner: about 0.97 at 100 Hz, 0.82 at 60 Hz, 0.71 at 50 Hz, 0.54 at
# 40 Hz.  A 65 Hz corner followed hearing more closely but took a third to
# a half off kick drums, whose fundamental sits at 50-60 Hz, and the beat
# felt weak; at 50 Hz the kick stays and the deepest sub-bass still drops.
# The 20 ms analysis window cannot tell 46 Hz from 60 Hz (its bins are
# 50 Hz apart), so the weighting is a real filter on the audio rather than
# a weight on the bins.
#
# The corner is the Low Cut setting.  It follows what the speakers can
# play: with a subwoofer or sealed headphones the sub-bass is heard and
# felt, and 0 turns the weighting off.
AUDIO_LOW_HEARING_CORNER_HZ = 50.0
AUDIO_LOW_CUT_MAX_HZ = 80.0
# A 20 ms window holds only one or two cycles of a 40-70 Hz bass, so the Low
# reading of a perfectly steady bass note swings 15-30% from hop to hop with
# the wave's phase.  Felt through the fast attack and slower release, that
# swing turns a held bass into a grainy sawtooth.  The Low band therefore
# reads the highest of its last few hops: a rise still shows at once, a
# steady note swings only 3-9%, and a note's end comes at most 10 ms later.
AUDIO_LOW_HOLD_HOPS = 3


class _LowHearingFilter:
    """Causal second-order Butterworth high-pass, kept across hops."""

    def __init__(self, sample_rate, corner_hz=AUDIO_LOW_HEARING_CORNER_HZ):
        omega = 2.0 * math.pi * float(corner_hz) / float(sample_rate)
        cos_omega = math.cos(omega)
        alpha = math.sin(omega) / (2.0 * math.sqrt(0.5))
        a0 = 1.0 + alpha
        self.b0 = (1.0 + cos_omega) / 2.0 / a0
        self.b1 = -(1.0 + cos_omega) / a0
        self.b2 = self.b0
        self.a1 = -2.0 * cos_omega / a0
        self.a2 = (1.0 - alpha) / a0
        self.reset()

    def reset(self):
        self.x1 = self.x2 = self.y1 = self.y2 = 0.0

    def process(self, samples):
        b0, b1, b2, a1, a2 = self.b0, self.b1, self.b2, self.a1, self.a2
        x1, x2, y1, y2 = self.x1, self.x2, self.y1, self.y2
        output = []
        append = output.append
        for x in np.asarray(samples, dtype=np.float64).tolist():
            y = b0 * x + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
            x2, x1 = x1, x
            y2, y1 = y1, y
            append(y)
        # Denormals after long silence would slow the loop to a crawl.
        if abs(y1) < 1e-20 and abs(y2) < 1e-20:
            y1 = y2 = 0.0
        self.x1, self.x2, self.y1, self.y2 = x1, x2, y1, y2
        return np.asarray(output, dtype=np.float32)


@lru_cache(maxsize=8)
def _spectral_plan(sample_count, sample_rate):
    """Cache the immutable FFT window and band bins used on every audio hop."""
    # A symmetric Hann window suppresses the newest samples over half the
    # window, adding perceptible onset lag in a causal real-time stream. This
    # asymmetric window rises as a half-Hann across the older samples and
    # only closes over the newest 1/5 (4 ms at 20 ms).  Closing the right
    # edge matters: an open edge leaked a loud bass tone into the 300 Hz+
    # bands at about -16 dB, while this short taper keeps it near -33 dB.
    # A new tone reaches ~56% after 5 ms (was ~68%) and ~92% after 10 ms
    # (was ~90%); shorter tapers leaked more and broke steady-bass stability.
    fall = max(1, sample_count // 5)
    rise = max(1, sample_count - fall)
    window = np.empty(sample_count, dtype=np.float32)
    window[:rise] = np.sin(0.5 * math.pi * np.arange(rise) / rise) ** 2
    window[rise:] = np.cos(
        0.5 * math.pi * (np.arange(sample_count - rise) + 0.5) / fall
    ) ** 2
    window_power = float(np.mean(window * window))
    frequencies = np.fft.rfftfreq(sample_count, 1.0 / float(sample_rate))
    denominator = max(1e-12, sample_count * sample_count * window_power)
    band_bins = []
    for low_hz, high_hz in AUDIO_BANDS_HZ:
        band_bins.append((
            int(np.searchsorted(frequencies, low_hz, side="left")),
            int(np.searchsorted(frequencies, high_hz, side="left")),
        ))
    window.setflags(write=False)
    return window, denominator, tuple(band_bins)


# Onset correction.  Even the asymmetric window gives the newest 5 ms hop
# only about a third of its energy, so a sound that has just started reads
# at 31-58% of its level (bass lowest) and a short hit reaches its peak
# reading only after about 15 ms.  When the newest hop is clearly louder
# than the hops just before it, the window reading is split into the old
# sound and the new hop, and each band is lifted to the level the new hop
# implies.  Hop energy over the mean of the previous hops: where the lift
# starts and where it is full.  Steady bass swings far less than this
# between hops, so it is left alone.
ONSET_RATIO_START = 2.5
ONSET_RATIO_FULL = 6.0
ONSET_HISTORY_HOPS = 3
# The next window still reads low, but it no longer holds only one hop of
# the new sound; correcting it again overshoots (a 40 Hz tone read 152%).
ONSET_COOLDOWN_HOPS = 2
ONSET_MIN_ENERGY = 1e-6


@lru_cache(maxsize=8)
def _newest_hop_share(sample_count, hop_frames, sample_rate):
    """Return the share of window energy that falls on the newest hop."""
    window, _denominator, _bins = _spectral_plan(sample_count, sample_rate)
    weights = np.asarray(window, dtype=np.float64) ** 2
    total = float(np.sum(weights))
    if total <= 0.0 or hop_frames <= 0:
        return 1.0
    return max(1e-3, min(1.0, float(np.sum(weights[-hop_frames:])) / total))


def _onset_strength(hop_energy, history):
    """Return 0..1: how clearly this hop starts a new, louder sound."""
    if hop_energy <= ONSET_MIN_ENERGY:
        return 0.0
    before = sum(history) / len(history) if history else 0.0
    ratio = hop_energy / max(before, 1e-8)
    position = (ratio - ONSET_RATIO_START) / (
        ONSET_RATIO_FULL - ONSET_RATIO_START
    )
    position = max(0.0, min(1.0, position))
    return position * position * (3.0 - 2.0 * position)


def _onset_corrected_band_rms(band_rms, previous_band_rms, onset, new_share):
    """Lift each band toward the level the newest hop implies.

    The window reading is old_level^2 * (1 - share) + new_level^2 * share,
    with the previous reading standing in for the old level.  The lift is
    capped at what a sound starting in the newest hop can be under-read by,
    and never lowers a band.
    """
    if onset <= 0.0 or not 0.0 < new_share < 1.0:
        return tuple(band_rms)
    cap = 1.0 / math.sqrt(new_share)
    corrected = []
    for level, old in zip(band_rms, previous_band_rms):
        level = max(0.0, float(level))
        old = max(0.0, float(old))
        new_energy = (level * level - old * old * (1.0 - new_share)) / new_share
        estimate = min(math.sqrt(max(0.0, new_energy)), level * cap)
        corrected.append(level + onset * max(0.0, estimate - level))
    return tuple(corrected)


# The default Windows playback device, read through Core Audio so a change
# is seen without restarting PortAudio, whose device list is fixed when it
# starts.  Audio software that adds or switches the default device (a virtual
# sound card, an effects app, Bluetooth headphones) would otherwise leave the
# capture on the old device until the controller is reconnected.
_CLSID_MM_DEVICE_ENUMERATOR = "{BCDE0395-E52F-467C-8E3D-C4579291692E}"
_IID_IMM_DEVICE_ENUMERATOR = "{A95664D2-9614-4F35-A746-DE8DB63617E6}"
_E_RENDER = 0
_E_CONSOLE = 0
_CLSCTX_ALL = 0x17
_COINIT_APARTMENTTHREADED = 0x2


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", ctypes.c_ulong),
        ("Data2", ctypes.c_ushort),
        ("Data3", ctypes.c_ushort),
        ("Data4", ctypes.c_ubyte * 8),
    ]


@lru_cache(maxsize=1)
def _ole32():
    ole32 = ctypes.WinDLL("ole32")
    ole32.CLSIDFromString.argtypes = (
        ctypes.c_wchar_p, ctypes.POINTER(_GUID),
    )
    ole32.CLSIDFromString.restype = ctypes.c_long
    ole32.CoInitializeEx.argtypes = (ctypes.c_void_p, ctypes.c_ulong)
    ole32.CoInitializeEx.restype = ctypes.c_long
    ole32.CoUninitialize.argtypes = ()
    ole32.CoUninitialize.restype = None
    ole32.CoCreateInstance.argtypes = (
        ctypes.POINTER(_GUID), ctypes.c_void_p, ctypes.c_ulong,
        ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p),
    )
    ole32.CoCreateInstance.restype = ctypes.c_long
    ole32.CoTaskMemFree.argtypes = (ctypes.c_void_p,)
    ole32.CoTaskMemFree.restype = None
    return ole32


def _com_method(obj, index, *argtypes):
    vtable = ctypes.cast(
        obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))
    )[0]
    prototype = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *argtypes)
    return prototype(vtable[index])


def _default_render_endpoint_id():
    """Return the default playback endpoint's ID, or None if unknown."""
    if sys.platform != "win32":
        return None
    try:
        ole32 = _ole32()
    except (OSError, AttributeError):
        return None
    hr = ole32.CoInitializeEx(None, _COINIT_APARTMENTTHREADED)
    # S_OK and S_FALSE must be balanced; a thread already in another COM
    # mode can still make the calls.
    initialized = hr in (0, 1)
    enumerator = ctypes.c_void_p()
    device = ctypes.c_void_p()
    text = ctypes.c_void_p()
    try:
        clsid = _GUID()
        iid = _GUID()
        if (
            ole32.CLSIDFromString(_CLSID_MM_DEVICE_ENUMERATOR, ctypes.byref(clsid))
            or ole32.CLSIDFromString(_IID_IMM_DEVICE_ENUMERATOR, ctypes.byref(iid))
        ):
            return None
        if ole32.CoCreateInstance(
            ctypes.byref(clsid), None, _CLSCTX_ALL, ctypes.byref(iid),
            ctypes.byref(enumerator),
        ) or not enumerator.value:
            return None
        # IMMDeviceEnumerator::GetDefaultAudioEndpoint
        get_default = _com_method(
            enumerator, 4, ctypes.c_int, ctypes.c_int,
            ctypes.POINTER(ctypes.c_void_p),
        )
        if get_default(
            enumerator, _E_RENDER, _E_CONSOLE, ctypes.byref(device)
        ) or not device.value:
            return None
        # IMMDevice::GetId
        get_id = _com_method(device, 5, ctypes.POINTER(ctypes.c_void_p))
        if get_id(device, ctypes.byref(text)) or not text.value:
            return None
        return ctypes.wstring_at(text.value)
    except (OSError, ValueError):
        return None
    finally:
        if text.value:
            ole32.CoTaskMemFree(text)
        for interface in (device, enumerator):
            if interface.value:
                _com_method(interface, 2)(interface)  # IUnknown::Release
        if initialized:
            ole32.CoUninitialize()


class AudioHaptics:
    """Capture the default WASAPI loopback device on a background thread."""

    # Longer than one WASAPI shared-mode period plus scheduling jitter, so a
    # normally flowing stream never receives synthetic silence.
    LOOPBACK_STALL_SECONDS = 0.040
    # How often capture checks that it is still on the default playback
    # device, and how long it waits before retrying after a failure.
    DEVICE_CHECK_SECONDS = 1.0
    CAPTURE_RETRY_SECONDS = 2.0
    # Sound sources that cannot be updated for this long restart capture.
    SOURCE_REFRESH_GIVE_UP_SECONDS = 10.0
    # A stream that ran this long before stopping starts a new run of stops,
    # which is reported again.
    CAPTURE_STALL_RESET_SECONDS = 30.0
    # Below this envelope level every amplitude rounds to zero.
    IDLE_LEVEL = 1e-3
    # Detail Boost reaches its full lift at this routed level.
    CURVE_KNEE = 0.15

    def __init__(self, config, level_callback):
        self._level_callback = level_callback
        self._running = False
        self._thread = None
        self._stream = None
        self._audio = None
        self._stop_event = threading.Event()
        # Reentrant: a finished capture restarts itself while holding it.
        self._lifecycle_lock = threading.RLock()
        self._generation = 0
        self._restart_after_exit = False
        self._closed = False
        self._apply_config(config)

    def _apply_config(self, config):
        """Replace scalar DSP settings without touching the WASAPI stream."""
        section = "audio_haptics"
        self.mode = config.get(section, "mode", fallback="GAME").strip().upper()
        if self.mode not in ("GAME", "AUDIO", "MIX"):
            self.mode = "GAME"
        self.strength = _bounded_float(config, section, "strength", 0.32, 0, 1)
        # Detail Boost is the user-facing form of the audio power curve:
        # 0.00 keeps the linear response; the exponent is 1 - boost.
        self.detail_boost = _bounded_float(
            config, section, "detail_boost", 0.0, 0.0, 0.70
        )
        legacy_low_gain = _bounded_float(
            config, section, "low_gain", 1.0, 0, 2
        )
        legacy_high_gain = _bounded_float(
            config, section, "high_gain", 1.0, 0, 2
        )
        legacy_band_gains = tuple(
            legacy_low_gain * (1.0 - blend) + legacy_high_gain * blend
            for blend in (0.0, 0.2, 0.4, 0.6, 0.8, 1.0)
        )
        legacy_band_gains = tuple(round(value, 2) for value in legacy_band_gains)
        self.band_gains = tuple(
            _bounded_float(
                config, section, f"band_{index}_gain", fallback, 0, 2
            )
            for index, fallback in enumerate(legacy_band_gains, start=1)
        )
        self.lf_hf_balance = _bounded_float(
            config, section, "lf_hf_balance", 0.0, -1.0, 1.0
        )
        self.noise_gate = _bounded_float(
            config, section, "noise_gate", 0.040, 0, 0.25
        )
        self.voice_suppression = _bounded_float(
            config, section, "voice_suppression", 0.0, 0.0, 1.0
        )
        self.low_cut_hz = _bounded_float(
            config, section, "low_cut_hz", AUDIO_LOW_HEARING_CORNER_HZ,
            0.0, AUDIO_LOW_CUT_MAX_HZ,
        )
        self.hf_rhythm = _bounded_float(
            config, section, "hf_rhythm", 0.0, 0.0, 1.0
        )
        # Applications turned off under Source; empty hears everything.
        self.excluded_sources = parse_source_list(
            config.get(section, "excluded_sources", fallback="")
        )
        self.attack_ms = _bounded_float(config, section, "attack_ms", 6, 1, 500)
        self.release_ms = _bounded_float(
            config, section, "release_ms", 100, 5, 2000
        )

    def reconfigure(self, config):
        """Apply a profile while preserving any live PyAudio/WASAPI stream."""
        # Keep an open native stream across profile changes; repeatedly closing
        # and reopening PortAudio can crash in ntdll on some Windows systems.
        with self._lifecycle_lock:
            self._apply_config(config)
            mode = self.mode
            if mode == "GAME":
                # Serialize the handoff clear after any in-flight capture
                # callback so audio cannot re-enable rumble after GAME starts.
                self._level_callback(0.0, 0.0)
        if mode in ("AUDIO", "MIX"):
            self.start()

    def start(self):
        if self.mode == "GAME":
            return False
        with self._lifecycle_lock:
            self._closed = False
            thread = self._thread
            if thread is not None and thread.is_alive():
                if self._stop_event.is_set() or not self._running:
                    self._restart_after_exit = True
                    return False
                return True
            self._thread = None
            self._restart_after_exit = False
            self._generation += 1
            generation = self._generation
            stop_event = threading.Event()
            self._stop_event = stop_event
            self._running = True
            thread = threading.Thread(
                target=self._capture_loop,
                args=(generation, stop_event),
                daemon=True,
                name="AudioHapticsCapture",
            )
            self._thread = thread
            thread.start()
            return True

    def close(self):
        with self._lifecycle_lock:
            # Also cancels a retry that capture has already decided on.
            self._closed = True
            self._restart_after_exit = False
            self._running = False
            self._stop_event.set()
            # Synchronize with any in-flight capture callback before returning.
            self._level_callback(0.0, 0.0)
            thread = self._thread
        if (
            thread is not None
            and thread.is_alive()
            and threading.current_thread() is not thread
        ):
            thread.join(timeout=1.0)
        stopped = thread is None or not thread.is_alive()
        if stopped:
            with self._lifecycle_lock:
                if self._thread is thread:
                    self._thread = None
        return stopped

    def _emit_capture_levels(
        self, lf, hf, stop_event, lf_tilt=0.0, hf_tilt=0.0,
    ):
        """Serialize native-capture output with shutdown, even after late reads.

        Tilts are the -1..1 frequency-follow positions; the receiver decides
        how far, if at all, they move the HD Rumble frequencies.
        """
        with self._lifecycle_lock:
            if not self._running or stop_event.is_set() or self.mode == "GAME":
                return False
            self._level_callback(lf, hf, lf_tilt, hf_tilt)
            return True

    def _wants_source_filter(self):
        """Whether capture should hear only the applications left on."""
        return bool(self.excluded_sources) and (
            process_loopback_supported()
            and not getattr(self, "_process_loopback_failed", False)
        )

    def _open_source_mixer(self):
        """Open per-application capture, or None to hear everything."""
        if not self._wants_source_filter():
            if self.excluded_sources and not process_loopback_supported():
                if not getattr(self, "_source_filter_reported", False):
                    print(_tr(
                        "這個 Windows 版本不支援依程式選擇聲音來源"
                        "（需要 Windows 11），改為聽全部聲音",
                        "This version of Windows cannot pick sound sources "
                        "by application (Windows 11 is needed); hearing all "
                        "sound instead",
                    ))
                    self._source_filter_reported = True
            return None
        try:
            return ProcessLoopbackMixer.open(self.excluded_sources)
        except ProcessLoopbackUnsupported as exc:
            self._give_up_source_filter(exc)
            return None
        # Any other OSError (no default device for a moment, a device
        # change) is a capture failure: the loop retries the same way, so
        # the excluded applications stay excluded once it works again.

    def _give_up_source_filter(self, exc):
        """Hear all sound from now on: this Windows cannot pick by app."""
        self._process_loopback_failed = True
        print(_tr(
            f"無法依程式擷取聲音，改為聽全部聲音：{exc}",
            f"Could not capture sound by application; hearing all "
            f"sound instead: {exc}",
        ))

    def _capture_loop(self, generation, stop_event):
        audio = None
        stream = None
        retry = False
        try:
            mixer = self._open_source_mixer()
            if mixer is not None:
                stream = mixer
                sample_rate = mixer.sample_rate
                channels = mixer.channels
                source_name = _tr(
                    "已排除 " + "、".join(self.excluded_sources),
                    # Quoted names are left alone by translate_text().
                    "excluding " + ", ".join(
                        f'"{name}"' for name in self.excluded_sources
                    ),
                )
            else:
                import pyaudiowpatch as pyaudio

                audio = pyaudio.PyAudio()
                device = self._default_loopback_device(pyaudio, audio)
                sample_rate = int(device["defaultSampleRate"])
                channels = max(1, int(device["maxInputChannels"]))
                source_name = device["name"]
            # Read a small hop for low latency, while retaining a 20 ms
            # rolling window so the lowest EQ bands keep useful resolution.
            hop_frames = max(128, min(512, sample_rate // 200))
            analysis_frames = max(512, min(2048, sample_rate // 50))
            if mixer is None:
                stream = audio.open(
                    format=pyaudio.paFloat32,
                    channels=channels,
                    rate=sample_rate,
                    input=True,
                    input_device_index=int(device["index"]),
                    frames_per_buffer=hop_frames,
                )
            with self._lifecycle_lock:
                if generation == self._generation:
                    self._audio = audio
                    self._stream = stream
            if not getattr(self, "_capture_stall_reported", False):
                print(f"音訊震動已啟動：{source_name}")
            self._capture_failure_reported = False
            endpoint = _default_render_endpoint_id()
            started_at = time.monotonic()
            stale_reason = {"value": None}
            # When the sound sources first could not be updated, if they
            # still cannot.
            refresh_failure = {"since": None}

            def capture_is_stale():
                if (mixer is not None) != self._wants_source_filter():
                    # Source turned all applications on, or some off.
                    stale_reason["value"] = "sources"
                    return True
                if mixer is not None:
                    # Follow applications that start or stop playing, and
                    # a profile that turns different ones off.
                    mixer.set_excluded(self.excluded_sources)
                    failing_too_long = False
                    try:
                        mixer.refresh()
                    except OSError as exc:
                        # No default device or process list for a moment:
                        # keep what is captured and look again next time,
                        # but say so, and start over if it does not pass.
                        now = time.monotonic()
                        if refresh_failure["since"] is None:
                            refresh_failure["since"] = now
                            print(_tr(
                                f"無法更新聲音來源，暫時沿用目前的擷取：{exc}",
                                "Could not update the sound sources; keeping "
                                f"the current capture for now: {exc}",
                            ))
                        failing_too_long = (
                            now - refresh_failure["since"]
                            >= self.SOURCE_REFRESH_GIVE_UP_SECONDS
                        )
                    else:
                        refresh_failure["since"] = None
                    if mixer.unsupported:
                        self._give_up_source_filter(mixer.unsupported)
                        stale_reason["value"] = "sources"
                        return True
                    if failing_too_long:
                        stale_reason["value"] = "stalled"
                        return True
                    return False
                is_active = getattr(stream, "is_active", None)
                if is_active is not None and not is_active():
                    stale_reason["value"] = "stalled"
                    return True
                current = _default_render_endpoint_id()
                if (
                    endpoint is not None
                    and current is not None
                    and current != endpoint
                ):
                    stale_reason["value"] = "device"
                    return True
                return False

            result = self._process_stream(
                sample_rate,
                channels,
                hop_frames,
                analysis_frames,
                stream=stream,
                stop_event=stop_event,
                device_check=capture_is_stale,
            )
            if result == "restart" and not stop_event.is_set():
                if stale_reason["value"] == "sources":
                    retry = True
                elif stale_reason["value"] == "device":
                    self._capture_stall_reported = False
                    print(_tr(
                        "Windows 播放裝置已變更，重新開始音訊震動擷取",
                        "The Windows playback device changed; restarting "
                        "audio rumble capture",
                    ))
                    retry = True
                else:
                    # The stream stopped on the same device (another app
                    # took it exclusively, a driver reset).  Reopening at
                    # once would cycle PortAudio every second, which can
                    # crash in ntdll on some systems, so wait like a failed
                    # open does and report a run of stops only once.
                    if (
                        time.monotonic() - started_at
                        >= self.CAPTURE_STALL_RESET_SECONDS
                    ):
                        self._capture_stall_reported = False
                    if not getattr(self, "_capture_stall_reported", False):
                        print(_tr(
                            "音訊震動擷取中斷，稍後自動重新開始",
                            "Audio rumble capture stopped; restarting it "
                            "shortly",
                        ))
                        self._capture_stall_reported = True
                    retry = not stop_event.wait(self.CAPTURE_RETRY_SECONDS)
        except ImportError:
            print("音訊震動無法啟動：缺少 PyAudioWPatch；遊戲震動仍可正常使用。")
        except Exception as exc:
            if not stop_event.is_set():
                # Report once; a device that stays unusable must not flood
                # the console every retry.
                if not getattr(self, "_capture_failure_reported", False):
                    print(f"音訊震動擷取失敗：{exc}")
                    print(_tr(
                        "會自動重試，不需要重新連接手把",
                        "Retrying automatically; there is no need to "
                        "reconnect the controller",
                    ))
                    self._capture_failure_reported = True
                retry = not stop_event.wait(self.CAPTURE_RETRY_SECONDS)
        finally:
            current_thread = threading.current_thread()
            with self._lifecycle_lock:
                if (
                    generation == self._generation
                    and self._thread is current_thread
                ):
                    if self._running and not stop_event.is_set():
                        # Unexpected native-capture termination still clears rumble.
                        self._level_callback(0.0, 0.0)
                    self._running = False
                    stop_event.set()
            if stream is not None:
                try:
                    stream.stop_stream()
                except Exception:
                    pass
                try:
                    stream.close()
                except Exception:
                    pass
            if audio is not None:
                try:
                    audio.terminate()
                except Exception:
                    pass
            with self._lifecycle_lock:
                if (
                    generation == self._generation
                    and self._thread is current_thread
                ):
                    if self._stream is stream:
                        self._stream = None
                    if self._audio is audio:
                        self._audio = None
                    self._thread = None
                    restart = (
                        (self._restart_after_exit or retry)
                        and not self._closed
                        and self.mode in ("AUDIO", "MIX")
                    )
                    self._restart_after_exit = False
                    if restart:
                        # Under the lock, so close() runs either before this
                        # check or after the new thread can be stopped.
                        self.start()

    def _default_loopback_device(self, pyaudio, audio=None):
        audio = self._audio if audio is None else audio
        wasapi = audio.get_host_api_info_by_type(pyaudio.paWASAPI)
        output = audio.get_device_info_by_index(
            wasapi["defaultOutputDevice"]
        )
        if output.get("isLoopbackDevice"):
            return output
        loopback = audio.get_wasapi_loopback_analogue_by_dict(output)
        if loopback is None:
            raise RuntimeError(_tr(
                "找不到預設 Windows 輸出裝置的 loopback 端點",
                "Could not find the loopback endpoint for the default "
                "Windows output device",
            ))
        return loopback

    def _process_stream(
        self,
        sample_rate,
        channels,
        hop_frames,
        analysis_frames=None,
        *,
        stream=None,
        stop_event=None,
        device_check=None,
    ):
        """Turn the loopback stream into rumble until stopped.

        Returns ``"restart"`` when ``device_check`` reports that the capture
        no longer follows the default playback device.
        """
        stream = self._stream if stream is None else stream
        stop_event = self._stop_event if stop_event is None else stop_event
        lf_envelope = 0.0
        hf_envelope = 0.0
        lf_tilt = 0.0
        hf_tilt = 0.0
        texture_state = _empty_texture_state()
        feature_state = _empty_feature_state()
        previous_band_levels = (0.0,) * len(AUDIO_BANDS_HZ)
        previous_feature_levels = (0.0,) * len(AUDIO_BANDS_HZ)
        previous_band_rms = (0.0,) * len(AUDIO_BANDS_HZ)
        low_hold = deque(maxlen=AUDIO_LOW_HOLD_HOPS)
        onset_history = deque(maxlen=ONSET_HISTORY_HOPS)
        onset_cooldown = 0
        hf_rhythm_state = _empty_hf_rhythm_state()
        if analysis_frames is None:
            analysis_frames = max(hop_frames, sample_rate // 50)
        analysis_frames = max(hop_frames, int(analysis_frames))
        # Starting with silence lets a new transient affect the first 5 ms
        # update instead of waiting for an entire 20 ms window to fill.
        rolling_audio = np.zeros(analysis_frames, dtype=np.float32)
        # The same window through the hearing filter, for the Low band.
        # Rebuilt when Low Cut changes; None when it is off.
        low_cut = None
        low_hearing = None
        rolling_low = np.zeros(analysis_frames, dtype=np.float32)
        # Left/right of the same window, for Voice Cut's centre cut.
        rolling_stereo = np.zeros((analysis_frames, 2), dtype=np.float32)
        # Voice detection needs two periods of a low voice, so it keeps its
        # own longer window; the 20 ms band analysis is unchanged.
        voice_frames = max(
            analysis_frames, int(round(sample_rate * VOICE_WINDOW_SECONDS))
        )
        voice_audio = np.zeros(voice_frames, dtype=np.float32)
        voice_evidence = 0.0
        voice_focus = 0.0
        voice_energy_ref = 0.0
        silent_bands = (0.0,) * len(AUDIO_BANDS_HZ)
        voice_level_profile = voice_energy_profile = silent_bands
        voice_delay_hops = max(1, int(round(
            VOICE_LOOKAHEAD_SECONDS * sample_rate / max(1, hop_frames)
        )))
        voice_delay = deque()

        hop_seconds = hop_frames / sample_rate
        new_hop_share = _newest_hop_share(
            analysis_frames, hop_frames, float(sample_rate)
        )
        silent_audio = np.zeros(
            (analysis_frames, max(1, int(channels))), dtype=np.float32
        )
        # Nothing has been emitted yet, so a stream that starts silent needs
        # no synthetic decay and must not generate callback traffic.
        output_idle = True
        stall_deadline = time.perf_counter() + self.LOOPBACK_STALL_SECONDS
        last_synthetic_time = None
        next_device_check = time.perf_counter() + self.DEVICE_CHECK_SECONDS

        while self._running and not stop_event.is_set():
            if device_check is not None:
                now = time.perf_counter()
                if now >= next_device_check:
                    next_device_check = now + self.DEVICE_CHECK_SECONDS
                    if device_check():
                        return "restart"
            samples = None
            get_read_available = getattr(
                stream, "get_read_available", None
            )
            if get_read_available is not None:
                available = max(0, int(get_read_available()))
                if available < hop_frames:
                    now = time.perf_counter()
                    if output_idle or now < stall_deadline:
                        missing_seconds = (
                            (hop_frames - available) / sample_rate
                        )
                        stop_event.wait(
                            timeout=max(0.0005, min(0.002, missing_seconds))
                        )
                        continue
                    # WASAPI loopback stops delivering packets when no
                    # application renders audio (e.g. a paused player).  The
                    # last level would otherwise be held and refreshed as
                    # continuous rumble, so feed silence until the release
                    # envelope has finished.  Windows may round the short
                    # waits up to its timer period, so each silent block
                    # covers the real elapsed time instead of one nominal hop.
                    if last_synthetic_time is None:
                        silent_frames = hop_frames
                    else:
                        silent_frames = int(round(
                            (now - last_synthetic_time) * sample_rate
                        ))
                    silent_frames = max(
                        hop_frames, min(analysis_frames, silent_frames)
                    )
                    samples = silent_audio[:silent_frames]
                    last_synthetic_time = now
                    stall_deadline = now + hop_seconds
            synthetic = samples is not None
            if not synthetic:
                last_synthetic_time = None
                data = stream.read(
                    hop_frames, exception_on_overflow=False
                )
                stall_deadline = (
                    time.perf_counter() + self.LOOPBACK_STALL_SECONDS
                )
                samples = np.frombuffer(data, dtype=np.float32)
                frame_count = len(samples) // channels
                if frame_count <= 0:
                    continue
                samples = samples[:frame_count * channels].reshape(
                    frame_count, channels
                )
            frame_count = len(samples)
            if self.mode == "GAME":
                # Keep draining the live stream so switching back to AUDIO/MIX
                # cannot replay stale buffered sound, but skip all DSP and
                # callback traffic while game rumble owns the output.
                rolling_audio.fill(0.0)
                voice_audio.fill(0.0)
                voice_evidence = 0.0
                voice_focus = 0.0
                voice_energy_ref = 0.0
                voice_level_profile = voice_energy_profile = silent_bands
                voice_delay.clear()
                lf_envelope = 0.0
                hf_envelope = 0.0
                lf_tilt = 0.0
                hf_tilt = 0.0
                texture_state = _empty_texture_state()
                feature_state = _empty_feature_state()
                previous_band_levels = (0.0,) * len(AUDIO_BANDS_HZ)
                previous_feature_levels = (0.0,) * len(AUDIO_BANDS_HZ)
                previous_band_rms = (0.0,) * len(AUDIO_BANDS_HZ)
                low_hold.clear()
                onset_history.clear()
                onset_cooldown = 0
                hf_rhythm_state = _empty_hf_rhythm_state()
                if low_hearing is not None:
                    low_hearing.reset()
                rolling_low[:] = 0.0
                rolling_stereo[:] = 0.0
                output_idle = True
                continue
            if not np.isfinite(samples).all():
                # One NaN or infinity would stay in the hearing filter for good.
                samples = np.nan_to_num(samples, nan=0.0, posinf=0.0, neginf=0.0)
            mono = _downmix(samples)
            if self.low_cut_hz != low_cut:
                low_cut = self.low_cut_hz
                low_hearing = (
                    _LowHearingFilter(sample_rate, low_cut)
                    if low_cut > 0.0 else None
                )
            low_mono = mono if low_hearing is None else low_hearing.process(mono)
            pair = _stereo_pair(samples)
            if frame_count >= analysis_frames:
                rolling_audio[:] = mono[-analysis_frames:]
                rolling_low[:] = low_mono[-analysis_frames:]
                rolling_stereo[:] = pair[-analysis_frames:]
            else:
                rolling_audio[:-frame_count] = rolling_audio[frame_count:]
                rolling_audio[-frame_count:] = mono
                rolling_low[:-frame_count] = rolling_low[frame_count:]
                rolling_low[-frame_count:] = low_mono
                rolling_stereo[:-frame_count] = rolling_stereo[frame_count:]
                rolling_stereo[-frame_count:] = pair
            if frame_count >= voice_frames:
                voice_audio[:] = mono[-voice_frames:]
            else:
                voice_audio[:-frame_count] = voice_audio[frame_count:]
                voice_audio[-frame_count:] = mono
            band_rms = _spectral_band_rms(
                rolling_audio, sample_rate, low_samples=rolling_low
            )
            low_hold.append(band_rms[0])
            band_rms = (max(low_hold),) + tuple(band_rms[1:])
            hop_energy = float(np.mean(mono * mono))
            hop_rms = math.sqrt(hop_energy)
            # Only a regular hop has a known share of the window; a longer
            # synthetic block replaces most of it.
            onset = (
                _onset_strength(hop_energy, onset_history)
                if frame_count == hop_frames else 0.0
            )
            if onset_cooldown > 0:
                onset = 0.0
                onset_cooldown -= 1
            elif onset > 0.0:
                onset_cooldown = ONSET_COOLDOWN_HOPS
            onset_history.append(hop_energy)
            raw_band_rms = band_rms
            band_rms = _onset_corrected_band_rms(
                band_rms, previous_band_rms, onset, new_hop_share
            )
            previous_band_rms = raw_band_rms
            hop_peak = float(np.max(np.abs(mono)))
            feature_energies = tuple(
                self._feature_energy_from_rms(rms, gain)
                for rms, gain in zip(band_rms, self.band_gains)
            )
            band_levels = tuple(
                self._level_from_rms(rms, gain)
                for rms, gain in zip(band_rms, self.band_gains)
            )
            block_seconds = frame_count / sample_rate
            if self.voice_suppression > 0.0:
                harmonicity, focus, voice_energy = _voice_cues(
                    voice_audio, sample_rate
                )
                voiced = harmonicity * focus
                if (
                    harmonicity < VOICE_IMPACT_HARMONICITY
                    and voice_energy > VOICE_IMPACT_RATIO * voice_energy_ref
                ):
                    # An explosion or a punch under dialogue lifts the held
                    # cut at once.
                    voice_evidence = harmonicity
                else:
                    # A syllable is cut from its first voiced hop; any
                    # attack time lets the onset through as a thump.
                    voice_evidence = _hold_voice_cue(
                        voice_evidence, harmonicity, block_seconds,
                        VOICE_RELEASE_SECONDS,
                    )
                voice_focus = _hold_voice_cue(
                    voice_focus, focus, block_seconds,
                    VOICE_FOCUS_RELEASE_SECONDS,
                )
                voice_energy_ref = _follow_feature_envelope(
                    voice_energy_ref, voice_energy, block_seconds,
                    VOICE_ENERGY_SECONDS,
                )
                voice_gains = _voice_band_gains(
                    voice_evidence * voice_focus, self.voice_suppression
                )
                free_rms = tuple(
                    rms * ratio for rms, ratio in zip(
                        band_rms,
                        _voice_free_ratios(
                            rolling_stereo, sample_rate, rolling_low
                        ),
                    )
                )
                free_levels = tuple(
                    self._level_from_rms(rms, gain)
                    for rms, gain in zip(free_rms, self.band_gains)
                )
                free_energies = tuple(
                    self._feature_energy_from_rms(rms, gain)
                    for rms, gain in zip(free_rms, self.band_gains)
                )
                voice_delay.append((
                    band_levels, feature_energies, hop_rms, hop_peak,
                    free_levels, free_energies,
                ))
                if len(voice_delay) > voice_delay_hops:
                    (
                        band_levels, feature_energies, hop_rms, hop_peak,
                        free_levels, free_energies,
                    ) = voice_delay.popleft()
                else:
                    band_levels = feature_energies = silent_bands
                    free_levels = free_energies = silent_bands
                    hop_rms = hop_peak = 0.0
                voice_level_profile = _follow_voice_profile(
                    voice_level_profile, band_levels, voiced, block_seconds
                )
                voice_energy_profile = _follow_voice_profile(
                    voice_energy_profile, feature_energies, voiced,
                    block_seconds,
                )
                # Both paths are cut, so syllable onsets do not register as
                # impacts and the routed baseline leaves impact headroom.
                band_levels = _suppress_voice(
                    band_levels, voice_gains, voice_level_profile,
                    free_levels,
                )
                feature_energies = _suppress_voice(
                    feature_energies, voice_gains, voice_energy_profile,
                    free_energies,
                )
            else:
                voice_evidence = 0.0
                voice_focus = 0.0
                voice_energy_ref = 0.0
                voice_level_profile = voice_energy_profile = silent_bands
                voice_delay.clear()
            feature_levels = tuple(
                min(1.0, energy) for energy in feature_energies
            )
            (
                lf_target,
                hf_target,
                feature_state,
                features,
                tactile,
            ) = _dsp_v2_targets(
                band_levels,
                previous_band_levels,
                self.lf_hf_balance,
                feature_state,
                block_seconds,
                analysis_frames / sample_rate,
                feature_levels=feature_levels,
                previous_feature_levels=previous_feature_levels,
                band_energies=feature_energies,
                hop_rms=hop_rms,
                peak_level=hop_peak,
            )
            previous_band_levels = band_levels
            previous_feature_levels = feature_levels
            # Followed even at 0 so raising the slider during a song starts
            # from the song's real recent level.
            rhythm_pulse, hf_rhythm_state = _hf_rhythm_level(
                feature_energies, hf_rhythm_state, block_seconds,
                self.strength,
            )
            if self.hf_rhythm > 0.0:
                rhythm_level = (
                    self.hf_rhythm * HF_RHYTHM_MAX_PUSH * rhythm_pulse
                )
                hf_target = hf_target + (1.0 - hf_target) * rhythm_level
            lf_target = self._shape_level(lf_target)
            hf_target = self._shape_level(hf_target)
            (
                lf_spectral, lf_presence, hf_spectral, hf_presence,
            ) = _channel_tilts(feature_energies, self.lf_hf_balance)
            texture, texture_state = _texture_offset(
                features, tactile, texture_state, block_seconds
            )
            if features.valid:
                lf_presence = max(lf_presence, TEXTURE_VALID_PRESENCE)
                hf_presence = max(hf_presence, TEXTURE_VALID_PRESENCE)
            repeating = _repeating(texture_state.activity)
            urgency = texture_state.transient * (1.0 - repeating)
            tilt_seconds = block_seconds / (
                1.0 + (REPEAT_TILT_SLOWDOWN - 1.0) * repeating
            )
            lf_tilt = _follow_tilt(
                lf_tilt, _texture_tilt(lf_spectral, texture), lf_presence,
                tilt_seconds, urgency,
            )
            hf_tilt = _follow_tilt(
                hf_tilt, _texture_tilt(hf_spectral, texture), hf_presence,
                tilt_seconds, urgency,
            )
            lf_envelope = self._smooth_envelope(
                lf_envelope, lf_target, block_seconds
            )
            hf_envelope = self._smooth_envelope(
                hf_envelope, hf_target, block_seconds
            )
            if synthetic and max(lf_envelope, hf_envelope) < self.IDLE_LEVEL:
                # Finish the synthetic release with one exact zero, then stop
                # producing silence until the stream delivers audio again.
                lf_envelope = 0.0
                hf_envelope = 0.0
                lf_tilt = 0.0
                hf_tilt = 0.0
                texture_state = _empty_texture_state()
                output_idle = True
            elif not synthetic:
                output_idle = lf_envelope <= 0.0 and hf_envelope <= 0.0
            self._emit_capture_levels(
                lf_envelope, hf_envelope, stop_event, lf_tilt, hf_tilt
            )

        # A capture stream can end without close() having been called.
        # Clear the final envelope once, but never emit after close() sets
        # stop_event (including a native read that finished late).
        if not stop_event.is_set() and self.mode != "GAME":
            with self._lifecycle_lock:
                if not stop_event.is_set() and not self._running and self.mode != "GAME":
                    self._level_callback(0.0, 0.0)

    def _level_from_rms(self, rms, gain):
        """Original user-facing linear Band Gain and Strength curve."""
        usable = self._usable_rms(rms)
        return min(1.0, usable * 4.0 * gain * self.strength)

    def _usable_rms(self, rms):
        if rms <= self.noise_gate:
            return 0.0
        return (rms - self.noise_gate) / max(1e-6, 1.0 - self.noise_gate)

    def _feature_energy_from_rms(self, rms, gain):
        """Strength-independent energy used only by tactile analysis.

        The square-root gain law intentionally lets per-band gain alter
        tactile spectral emphasis without allowing a 2.0 gain to linearly
        dominate Low/Mid/High ratios.  It never feeds baseline routing.
        """
        usable = self._usable_rms(rms)
        return usable * math.sqrt(max(0.0, float(gain)))

    def _shape_level(self, level):
        """Audio-only power curve applied after transient detection.

        The six-band levels stay linear so spectral flux and onset analysis
        are unchanged.  Shaping the routed target keeps 0 and full scale
        fixed while an exponent below 1.0 lifts quiet detail, so it widens the
        felt dynamic range without changing the maximum rumble.  Attack and
        release then operate on the shaped (felt) level.

        A plain power curve lifts most where the level is smallest, turning
        background sound just above the noise gate into constant buzz (an
        exponent of 0.75 multiplied a 0.01 level by about 3).  The lift therefore fades in
        with a smoothstep up to ``CURVE_KNEE``: near-gate levels stay linear
        and the curve shapes the mid range where detail is meaningful.
        """
        level = _clamp01(level)
        if self.detail_boost <= 0.0 or level <= 0.0:
            return level
        lifted = level ** (1.0 - self.detail_boost)
        blend = min(1.0, level / self.CURVE_KNEE)
        blend = blend * blend * (3.0 - 2.0 * blend)
        return level + (lifted - level) * blend

    def _smooth_envelope(self, current, target, block_seconds):
        duration_ms = self.attack_ms if target > current else self.release_ms
        coefficient = 1.0 - math.exp(
            -block_seconds / max(0.001, duration_ms / 1000.0)
        )
        return current + (target - current) * coefficient


def _bounded_float(config, section, option, fallback, minimum, maximum):
    try:
        value = config.getfloat(section, option, fallback=fallback)
    except (ValueError, TypeError):
        value = fallback
    return max(minimum, min(maximum, value))
