from __future__ import annotations

from urllib.parse import urlsplit

from studio_mac.providers import load_shipped_definitions


def test_the_wavespeed_manifest_is_one_picture_model() -> None:
    """The WaveSpeed manifest ships switched off, with one picture model."""

    definitions = load_shipped_definitions()
    found = [item for item in definitions if item.id == "wavespeed"]
    assert len(found) == 1
    definition = found[0]

    # The service is reached over https, on its own host.
    parts = urlsplit(definition.base_url)
    assert parts.scheme == "https"
    assert parts.hostname == "api.wavespeed.ai"

    # The service is not switched on yet.
    assert definition.enabled is False

    operation = definition.operations[0]
    assert operation.operation.value == "t2i"
    assert operation.media_type.value == "image"
    assert [model.id for model in operation.models] == [
        "google/nano-banana-2.1/text-to-image"
    ]

    # The service is asked in its synchronous way, so it answers with
    # the picture already made: there is nothing to ask about later.
    assert operation.submission_mode.value == "sync"
    assert operation.poll is None
    assert operation.request_id_selector is None

    # The question asks for the answer at once, and for the picture
    # inside that answer.
    template = operation.request_template
    assert template["enable_sync_mode"] is True
    assert template["enable_base64_output"] is True

    # The picture comes inside the answer of the service, so nothing is
    # ever fetched from a host: the schema wants one host named, and the
    # only one is the API of the service itself.
    assert operation.inline_base64_selector == "data.outputs.0"
    assert operation.download_url_selector is None
    assert set(operation.download_policy.allowed_hosts) <= {"api.wavespeed.ai"}


def test_the_wavespeed_manifest_can_edit_a_picture() -> None:
    """The WaveSpeed manifest also edits a picture, and says what it costs."""

    definitions = load_shipped_definitions()
    definition = next(item for item in definitions if item.id == "wavespeed")

    found = [item for item in definition.operations if item.operation.value == "edit"]
    assert len(found) == 1
    operation = found[0]

    # The service answers at once here too: the picture is in the answer.
    assert operation.media_type.value == "image"
    assert operation.submission_mode.value == "sync"
    assert operation.poll is None
    assert operation.request_id_selector is None

    assert [model.id for model in operation.models] == [
        "google/nano-banana-2.1/edit"
    ]

    # The picture to change is taken along, as one role that may carry a
    # few pictures at once.
    assert len(operation.inputs) == 1
    binding = operation.inputs[0]
    assert binding.role.value == "reference_image"
    assert binding.required is True
    assert binding.max_count == 4

    # The pictures are sent as a plain list of data addresses.
    template = operation.request_template
    assert template["images"] == "{input.reference_image.data_urls}"

    # The picture comes inside the answer of the service, as in the
    # picture from words.
    assert operation.inline_base64_selector == "data.outputs.0"
    assert operation.download_url_selector is None

    # The schema has no price per picture, so the job is priced at the
    # most it may cost: four pictures at two cents each.
    assert operation.cost_model is not None
    assert operation.cost_model.fixed_ticks_by_model == {
        "google/nano-banana-2.1/edit": 480000000
    }
