"""Describe takes a picture from the clipboard, and the operator's own words
about what to focus on go with it."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import textwrap

import httpx
import pytest
from pydantic import ValidationError

from studio_mac.connectors.base import SubmitContext
from studio_mac.connectors.minimax_describe import MiniMaxDescribeConnector
from studio_mac.describe import DESCRIBE_PROMPT, describe_prompt
from studio_mac.models import DescribeRequest
from tests.unit.test_minimax_describe import (  # noqa: F401 - fixtures
    SECRET,
    answer,
    describe_request,
    make_client,
    png_bytes,
    public_dns,
    settings,
)

WEB = Path(__file__).resolve().parents[2] / "studio_mac" / "web"


def test_the_question_takes_the_words_or_stays_as_it_was() -> None:
    assert describe_prompt(None) == DESCRIBE_PROMPT
    assert describe_prompt("   ") == DESCRIBE_PROMPT
    asked = describe_prompt("  only the\n outfit ")
    assert asked.startswith(DESCRIBE_PROMPT)
    assert asked.endswith("focus on this: only the outfit")
    assert len(describe_prompt("x" * 900)) == len(describe_prompt("x" * 500))


def test_the_request_takes_short_words_only() -> None:
    assert DescribeRequest(artifact_job_id="j", offbox_consent=True).direction is None
    assert DescribeRequest(artifact_job_id="j", direction="the shoes", offbox_consent=True).direction == "the shoes"
    with pytest.raises(ValidationError):
        DescribeRequest(artifact_job_id="j", direction="x" * 501, offbox_consent=True)


async def test_the_words_reach_the_service(settings, monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("MINIMAX_API_KEY", SECRET)
    sent: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return answer("Black leather boots.")

    connector = MiniMaxDescribeConnector(settings=settings, client=make_client(handler), api_key=None)
    folder = tmp_path / "job-1"
    folder.mkdir()
    (folder / "ref-1.png").write_bytes(png_bytes())
    request = describe_request().model_copy(update={"describe_direction": "only the boots"})
    await connector.submit(SubmitContext(job_id="job-1", request=request, artifact_dir=folder))
    text = json.loads(sent[0].content)["messages"][0]["content"][1]["text"]
    assert text == describe_prompt("only the boots")


def test_the_clipboard_gives_the_first_picture() -> None:
    script = textwrap.dedent(
        """
        const assert = require('node:assert/strict');
        const fs = require('node:fs');
        const vm = require('node:vm');
        class FakeFile { constructor(parts, name, opts) { this.name = name; this.type = opts.type; } }
        const context = {window: {StudioMac: {ui: {}, state: {}, screens: {}}, File: FakeFile}};
        vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), context);
        const D = context.window.StudioMac.describe;
        (async () => {
          const nav = {clipboard: {read: async () => [
            {types: ['text/plain'], getType: async () => 'words'},
            {types: ['image/jpeg'], getType: async () => 'blob'}
          ]}};
          const file = await D.clipboardPicture(nav);
          assert.equal(file.type, 'image/jpeg');
          assert.equal(file.name, 'pasted.jpeg');
          assert.equal(await D.clipboardPicture({clipboard: {read: async () => [{types: ['text/plain']}]}}), null);
          assert.equal(await D.clipboardPicture({clipboard: {read: async () => { throw new Error('denied'); }}}), null);
          assert.equal(await D.clipboardPicture({}), null);
          const picture = {type: 'image/png'};
          assert.equal(D.pastedPicture({clipboardData: {files: [{type: 'text/plain'}, picture]}}), picture);
          assert.equal(D.pastedPicture({clipboardData: {files: []}}), null);
          assert.equal(D.pastedPicture({}), null);
        })().catch((e) => { console.error(e); process.exit(1); });
        """
    )
    result = subprocess.run(["node", "-e", script, str(WEB / "describe.js")], text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
