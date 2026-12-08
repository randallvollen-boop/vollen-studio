"""An upscaled picture is a version of its source; other picture tools are not.

The runner fills ``parent_job_id`` when it normalizes a request. A picture
upscaled in ComfyUI names its source picture as its parent, like the
browser upscale does, so the gallery shows it as that picture's version.
Cut out and the other picture tools keep the source as an input only.
"""

from __future__ import annotations

import pytest

from studio_mac.models import (
    JobInput,
    JobInputRole,
    JobInputSource,
    JobSubmitRequest,
)
from studio_mac.runner import JobRunner


def _normalized(request: JobSubmitRequest) -> JobSubmitRequest:
    # _normalized reads nothing of the runner for typed inputs.
    return JobRunner._normalized(object.__new__(JobRunner), request)


def _picture(job_id: str = "source-job") -> JobInput:
    return JobInput(
        role=JobInputRole.REFERENCE_IMAGE,
        source=JobInputSource.JOB_ARTIFACT,
        id=job_id,
        artifact_id="source-artifact",
    )


def _request(tool: str, capability: str, engine: str, inputs: list[JobInput]) -> JobSubmitRequest:
    return JobSubmitRequest(
        tool_id=tool,
        connector_id="local_comfy",
        capability=capability,
        engine_id=engine,
        prompt="the person" if capability == "cutout" else "",
        inputs=inputs,
    )


@pytest.mark.parametrize("engine", ["esrgan_2x", "esrgan_4x"])
def test_an_upscaled_picture_names_its_source_as_parent(engine: str) -> None:
    request = _request("upscale", "image_upscale", engine, [_picture("source-job")])

    assert _normalized(request).parent_job_id == "source-job"


def test_a_parent_the_request_names_itself_wins() -> None:
    request = _request("upscale", "image_upscale", "esrgan_2x", [_picture("source-job")])
    request = request.model_copy(update={"parent_job_id": "named-parent"})

    assert _normalized(request).parent_job_id == "named-parent"


def test_an_uploaded_picture_claims_no_parent() -> None:
    upload = JobInput(
        role=JobInputRole.REFERENCE_IMAGE,
        source=JobInputSource.UPLOAD,
        id="upload-1",
    )
    request = _request("upscale", "image_upscale", "esrgan_2x", [upload])

    assert _normalized(request).parent_job_id is None


def test_cut_out_still_keeps_its_source_as_an_input_only() -> None:
    request = _request("cutout", "cutout", "sam3", [_picture("source-job")])

    assert _normalized(request).parent_job_id is None
