"""Give each person in one clean voice their own track."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

os.environ["HF_HUB_OFFLINE"] = "1"

import soundfile  # noqa: E402
import torch  # noqa: E402
from pyannote.audio import Pipeline  # noqa: E402

MODEL = "pyannote/speaker-diarization-community-1"
MAX_PEOPLE = 8


def split_people(voice: Path, outdir: Path) -> int:
    """Write one lined-up track for each person who was heard."""

    samples, sample_rate = soundfile.read(
        voice, dtype="float32", always_2d=True
    )
    mono = samples.mean(axis=1)
    waveform = torch.from_numpy(mono).unsqueeze(0)
    device = torch.device("mps" if torch.backends.mps.is_available() else "cpu")
    pipeline = Pipeline.from_pretrained(MODEL)
    pipeline.to(device)
    output = pipeline({"waveform": waveform, "sample_rate": sample_rate})
    diarization = getattr(output, "exclusive_speaker_diarization", None)
    if diarization is None:
        diarization = getattr(output, "speaker_diarization", output)

    turns: list[tuple[float, float, object]] = []
    talk_time: dict[object, float] = {}
    first_seen: dict[object, float] = {}
    for segment, _track, speaker in diarization.itertracks(yield_label=True):
        start = max(0.0, float(segment.start))
        end = max(start, float(segment.end))
        if end <= start:
            continue
        turns.append((start, end, speaker))
        talk_time[speaker] = talk_time.get(speaker, 0.0) + end - start
        first_seen[speaker] = min(first_seen.get(speaker, start), start)

    kept = sorted(talk_time, key=talk_time.get, reverse=True)[:MAX_PEOPLE]
    kept.sort(key=first_seen.get)
    outdir.mkdir(parents=True, exist_ok=True)
    for number, speaker in enumerate(kept, start=1):
        person = torch.zeros_like(waveform)
        for start, end, heard in turns:
            if heard != speaker:
                continue
            first = max(0, min(mono.shape[0], round(start * sample_rate)))
            last = max(first, min(mono.shape[0], round(end * sample_rate)))
            person[:, first:last] = waveform[:, first:last]
        soundfile.write(
            outdir / f"person-{number}.wav",
            person.squeeze(0).numpy(),
            sample_rate,
            subtype="PCM_16",
        )
    return len(kept)


def main() -> int:
    """Split the named clean voice and print how many people were heard."""

    if len(sys.argv) != 3:
        return 2
    try:
        people = split_people(Path(sys.argv[1]), Path(sys.argv[2]))
    except Exception as exc:  # noqa: BLE001 - the caller only needs a failed code
        print(str(exc), file=sys.stderr)
        return 1
    print(json.dumps({"people": people}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
