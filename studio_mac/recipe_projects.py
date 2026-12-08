"""A recipe and its chosen media, carried in one project archive."""

from __future__ import annotations

import copy
import json
import shutil
import stat
import uuid
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

from pydantic import ValidationError

from studio_mac.api.jobs import import_input_path
from studio_mac.errors import StudioMacError
from studio_mac.models import AssetKind, MediaType, RecipeCard, RecipeCreate, card_job_fields, validate_recipe
from studio_mac.models import parse_gallery_picture_id

# Media is copied a chunk at a time. Only the two small documents are read whole.
MAX_PROJECT_BYTES = 8 * 1024 * 1024 * 1024
MAX_DOCUMENT_BYTES = 1024 * 1024
MAX_PICTURE_BYTES = 64 * 1024 * 1024
RUNTIME_FIELDS = {"status", "job_id", "output", "error", "started_at", "takes", "selected_take_id"}


def _invalid(message: str = "That file is not a recipe project.") -> StudioMacError:
    return StudioMacError("invalid_request", message, status=422, public=True)


def _private_job(
    app: Any, job_id: str, seen: set[str] | None = None, *, include_self: bool = True,
) -> bool:
    """Check ownership before looking at any artifact or linked source."""

    seen = set() if seen is None else seen
    if job_id in seen:
        return False
    seen.add(job_id)
    job = app.state.jobs.get(job_id)
    if job is None:
        return False
    if include_self and job.hidden_private:
        return True
    # A job the operator made public by hand is public, whatever it was
    # made from: their choice ends the walk.
    if include_self and isinstance(job.result, dict) and job.result.get("operator_public"):
        return False
    parents = [job.parent_job_id]
    if isinstance(job.result, dict):
        parents.append(job.result.get("chain_root_job_id"))
    for item in (job.request or {}).get("inputs", []):
        if item.get("source") in ("job_artifact", "upload"):
            parents.append(item.get("id"))
        elif item.get("source") == "library_asset":
            asset_id = item.get("id") or ""
            if asset_id.startswith("gallery:"):
                picture = parse_gallery_picture_id(asset_id)
                parents.append(picture[0] if picture else "")
            else:
                asset = app.state.assets.metadata(asset_id)
                parents.append(asset.source_job_id if asset else None)
    for item in (job.request or {}).get("references", []):
        if item.get("job_id"):
            parents.append(item["job_id"])
        elif item.get("asset_id"):
            asset_id = item["asset_id"]
            if asset_id.startswith("gallery:"):
                picture = parse_gallery_picture_id(asset_id)
                parents.append(picture[0] if picture else "")
            else:
                asset = app.state.assets.metadata(asset_id)
                parents.append(asset.source_job_id if asset else None)
    return any(_private_job(app, str(parent), seen) for parent in parents if parent)


def _media(app: Any, source: str, source_id: str, selector: dict) -> tuple[Any, Path | None, str | None]:
    """Resolve only the named media, after checking its privacy."""

    if source == "library_asset" and source_id.startswith("gallery:"):
        picture = parse_gallery_picture_id(source_id)
        if picture is None:
            return None, None, "Missing"
        source, source_id = "job_artifact", picture[0]
        if app.state.jobs.get(source_id) is None:
            return None, None, "Missing"
        selector = {"artifact_id": picture[1]}
    if source == "library_asset":
        record = app.state.assets.metadata(source_id)
        if record and record.source_job_id and _private_job(app, record.source_job_id):
            return None, None, "Private"
        path = app.state.assets.safe_read_path(record) if record else None
    elif source == "video_library":
        record = app.state.videos.get(source_id)
        path = app.state.videos.safe_read_path(record) if record else None
    else:
        if _private_job(app, source_id):
            return None, None, "Private"
        records = app.state.artifacts.list_for_job(source_id)
        record = next((item for item in records if (
            item.artifact_id == selector["artifact_id"] if selector.get("artifact_id")
            else item.ordinal == (selector.get("ordinal") or 0)
        )), None)
        path = app.state.artifacts.safe_read_path(record) if record else None
    if path is None or not path.is_file():
        return None, None, "Missing"
    return record, path, None


def export_project(app: Any, recipe: Any, target: Path) -> None:
    """Write a portable definition and the kept results, not the take history."""

    files: list[dict] = []
    entries: list[tuple[Path, str]] = []
    skipped: list[dict] = []
    known: dict[tuple, str | None] = {}
    raw_cards = recipe.document["cards"]
    by_id = {card["card_id"]: card for card in raw_cards}
    blocked: set[tuple[str, str]] = set()

    def chosen(card: dict) -> dict:
        selected = next((take for take in card.get("takes", [])
                         if take["take_id"] == card.get("selected_take_id")), None)
        return (selected["output"] if selected else card.get("output")) or {}

    def identity(source: str, source_id: str) -> tuple[str, str]:
        if source == "library_asset" and source_id.startswith("gallery:"):
            picture = parse_gallery_picture_id(source_id)
            return "job_artifact", picture[0] if picture else ""
        return ("job_artifact" if source == "upload" else source, source_id)

    def block_card(card: dict, seen: set[str]) -> None:
        if card["card_id"] in seen:
            return
        seen.add(card["card_id"])
        output = chosen(card)
        if output.get("job_id"):
            blocked.add(identity("job_artifact", output["job_id"]))
        if output.get("asset_id"):
            blocked.add(identity("library_asset", output["asset_id"]))
        for item in card.get("inputs", []):
            if item.get("from_card") in by_id:
                block_card(by_id[item["from_card"]], seen)
            elif item.get("source") and item.get("id"):
                blocked.add(identity(item["source"], item["id"]))
        for character in card.get("request", {}).get("characters", []):
            blocked.add(identity("library_asset", character["asset_id"]))

    # A Private film's ingredients stay out too, even if another card uses them.
    for raw in raw_cards:
        output = chosen(raw)
        job_id = output.get("job_id")
        if output.get("asset_id"):
            source, source_id = identity("library_asset", output["asset_id"])
            if source == "job_artifact":
                job_id = source_id
            else:
                asset = app.state.assets.metadata(source_id)
                job_id = asset.source_job_id if asset else None
        if job_id and _private_job(app, job_id):
            block_card(raw, set())

    def include(source: str, source_id: str, selector: dict, card_id: str, role: str) -> str | None:
        if identity(source, source_id) in blocked:
            skipped.append({"card_id": card_id, "role": role, "reason": "Private"})
            return None
        record, path, reason = _media(app, source, source_id, selector)
        if reason:
            skipped.append({"card_id": card_id, "role": role, "reason": reason})
            return None
        portable_source = "job_artifact" if source == "library_asset" and getattr(record, "kind", None) is None else source
        key = (identity(portable_source, source_id)[0], getattr(record, "artifact_id", source_id))
        if key in known:
            return known[key]
        mime = record.mime_type
        media = "image" if mime.startswith("image/") else "video" if mime.startswith("video/") else "audio" if mime.startswith("audio/") else None
        if media is None:
            skipped.append({"card_id": card_id, "role": role, "reason": "Not picture, clip or sound"})
            return None
        # The archive never contains an original file name or a machine path.
        name = f"media/{len(files) + 1:03d}{path.suffix.lower()}"
        info = {"file": name, "mime_type": mime, "media_type": media}
        if portable_source == "library_asset":
            info.update(library_kind=str(record.kind), name=record.display_name)
        files.append(info)
        entries.append((path, name))
        known[key] = name
        return name

    cards = []
    manifest_cards = []
    for raw in recipe.document["cards"]:
        card = copy.deepcopy(raw)
        for key in RUNTIME_FIELDS:
            card.pop(key, None)
        card_id = card["card_id"]
        request = card.setdefault("request", {})
        # Runtime lineage and consent belong to this machine, not the next run.
        request.pop("parent_job_id", None)
        request.pop("offbox_consent", None)
        request.pop("inputs", None)
        request.pop("references", None)
        input_files = []
        inputs = []
        for item in card.get("inputs", []):
            if item.get("from_card"):
                inputs.append(item)
                input_files.append({"role": item["role"], "from_card": item["from_card"]})
                continue
            name = include(item["source"], item["id"], item, card_id, item["role"])
            input_files.append({"role": item["role"], "file": name})
            if name:
                if item["source"] == "library_asset" and item["id"].startswith("gallery:"):
                    item["source"] = "job_artifact"
                item["id"] = name
                item.pop("artifact_id", None)
                item.pop("ordinal", None)
                inputs.append(item)
        card["inputs"] = inputs
        characters = []
        for character in request.get("characters", []):
            name = include("library_asset", character["asset_id"], {}, card_id, "character")
            if name:
                character["asset_id"] = name
                characters.append(character)
                input_files.append({"role": "character", "file": name})
        if "characters" in request:
            request["characters"] = characters
        output = chosen(raw)
        result = None
        if output.get("asset_id"):
            result = include("library_asset", output["asset_id"], {}, card_id, "result")
        elif output.get("job_id"):
            result = include("job_artifact", output["job_id"], output, card_id, "result")
        cards.append(card)
        settings = card_job_fields(RecipeCard.model_validate(card))
        settings.update({key: card[key] for key in ("at_seconds", "library_kind", "library_name", "pause_after") if key in card})
        manifest_cards.append({"card_id": card_id, "type": card["type"],
                               "prompt": request.get("prompt", ""),
                               "engine": settings.get("engine_id"),
                               "settings": settings, "result": result, "inputs": input_files})
    results = {card["card_id"]: card["result"] for card in manifest_cards}
    for card in manifest_cards:
        for item in card["inputs"]:
            if item.get("from_card"):
                item["file"] = results.get(item["from_card"])
    document = {"name": recipe.name, "cards": cards}
    manifest = {"format": "studio-recipe-project", "version": 1, "name": recipe.name,
                "cards": manifest_cards, "files": files, "skipped": skipped}
    try:
        with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_STORED) as archive:
            for path, name in entries:
                archive.write(path, name)
            archive.writestr("recipe.json", json.dumps(document, ensure_ascii=False, indent=2))
            archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
    except BaseException:
        target.unlink(missing_ok=True)
        raise


def _document(archive: zipfile.ZipFile, name: str) -> dict:
    info = archive.getinfo(name)
    if info.file_size > MAX_DOCUMENT_BYTES:
        raise _invalid("The project document is too large.")
    value = json.loads(archive.read(info))
    if not isinstance(value, dict):
        raise _invalid()
    return value


def import_project(app: Any, source: Path, scratch: Path) -> Any:
    """Keep fresh uploads/library pictures and remap every portable reference.

    Archive names are lookup keys only. Nothing is extracted to a path supplied
    by the archive, and a failed import removes everything it just created.
    """

    jobs: list[str] = []
    assets: list[str] = []
    try:
        with zipfile.ZipFile(source) as archive:
            infos = archive.infolist()
            if len(infos) > 500 or len({item.filename for item in infos}) != len(infos):
                raise _invalid()
            for info in infos:
                path = PurePosixPath(info.filename)
                if (path.is_absolute() or ".." in path.parts or "\\" in info.filename
                        or stat.S_ISLNK(info.external_attr >> 16) or info.is_dir()):
                    raise _invalid()
            if sum(item.file_size for item in infos) > MAX_PROJECT_BYTES:
                raise _invalid("The project is too large.")
            document = _document(archive, "recipe.json")
            manifest = _document(archive, "manifest.json")
            if manifest.get("format") != "studio-recipe-project" or manifest.get("version") != 1:
                raise _invalid()
            payload = RecipeCreate.model_validate(document)
            validate_recipe(payload.cards, complete=False)
            files = manifest.get("files")
            rows = manifest.get("cards")
            if (not isinstance(files, list) or not isinstance(rows, list)
                    or not all(isinstance(row, dict) for row in rows + files)):
                raise _invalid()
            if [row.get("card_id") for row in rows] != [card.card_id for card in payload.cards]:
                raise _invalid()
            by_name = {}
            for entry in files:
                name = entry["file"]
                if not isinstance(name, str) or not name.startswith("media/") or name in by_name:
                    raise _invalid()
                info = archive.getinfo(name)
                media = MediaType(entry["media_type"])
                mime = entry["mime_type"]
                prefix = {MediaType.IMAGE: "image/", MediaType.VIDEO: "video/", MediaType.AUDIO: "audio/"}.get(media)
                if not prefix or not isinstance(mime, str) or not mime.startswith(prefix) or info.is_dir():
                    raise _invalid()
                if entry.get("library_kind"):
                    AssetKind(entry["library_kind"])
                    if media is not MediaType.IMAGE or info.file_size > MAX_PICTURE_BYTES:
                        raise _invalid()
                by_name[name] = entry
            if {info.filename for info in infos} != set(by_name) | {"recipe.json", "manifest.json"}:
                raise _invalid()
            # Validate all references before any library records are created.
            used = set()
            for card, row in zip(payload.cards, rows):
                for item in card.inputs:
                    if item.from_card is None:
                        used.add(item.id)
                for character in card.request.get("characters", []):
                    name = character["asset_id"]
                    used.add(name)
                    if by_name.get(name, {}).get("media_type") != "image":
                        raise _invalid()
                if row.get("result"):
                    used.add(row["result"])
            if not used.issubset(by_name):
                raise _invalid("The project is missing one of its files.")
            mapped = {}
            for name, entry in by_name.items():
                if name not in used:
                    continue
                incoming = scratch / uuid.uuid4().hex
                with archive.open(name) as reader, incoming.open("wb") as writer:
                    shutil.copyfileobj(reader, writer, length=1024 * 1024)
                if entry.get("library_kind"):
                    kind = AssetKind(entry["library_kind"])
                    base = str(entry.get("name") or "Imported picture").strip()[:60] or "Imported picture"
                    display_name = base
                    number = 2
                    while app.state.assets.find_by_name(kind, display_name):
                        suffix = f" {number}"
                        display_name = base[:60 - len(suffix)] + suffix
                        number += 1
                    asset = app.state.assets.create_from_bytes(
                        kind=kind, display_name=display_name, content=incoming.read_bytes(),
                        mime_type=entry["mime_type"],
                    )
                    assets.append(asset.asset_id)
                    mapped[name] = {"asset_id": asset.asset_id}
                else:
                    job_id = uuid.uuid4().hex
                    jobs.append(job_id)
                    import_input_path(app, incoming, entry["mime_type"], MediaType(entry["media_type"]),
                                      job_id=job_id, max_bytes=MAX_PROJECT_BYTES, source_tool="recipe-project")
                    mapped[name] = {"job_id": job_id}
            cards = []
            for card, row in zip(payload.cards, rows):
                data = card.model_dump(mode="json", exclude=RUNTIME_FIELDS)
                for item in data["inputs"]:
                    if item.get("from_card"):
                        continue
                    output = mapped[item["id"]]
                    item.update(source="library_asset" if "asset_id" in output else "job_artifact",
                                id=output.get("asset_id") or output["job_id"], artifact_id=None, ordinal=None)
                for character in data["request"].get("characters", []):
                    output = mapped[character["asset_id"]]
                    if "asset_id" in output:
                        character["asset_id"] = output["asset_id"]
                    else:
                        job_id = output["job_id"]
                        artifact = app.state.artifacts.list_for_job(job_id)[0]
                        character["asset_id"] = f"gallery:{job_id}:{artifact.artifact_id}"
                data["request"].pop("parent_job_id", None)
                data["request"].pop("offbox_consent", None)
                # Only typed card inputs are portable; embedded job inputs are not.
                data["request"].pop("inputs", None)
                data.update(status="waiting", job_id=None, output=None, error=None, started_at=None,
                            takes=[], selected_take_id=None)
                if row.get("result"):
                    output = mapped[row["result"]]
                    take_id = output.get("job_id") or output["asset_id"]
                    data.update(status="done", job_id=output.get("job_id"), output=output,
                                selected_take_id=take_id,
                                takes=[{"take_id": take_id, "job_id": output.get("job_id"), "output": output,
                                        "completed_at": app.state.runner.now().isoformat()}])
                cards.append(data)
            imported = RecipeCreate.model_validate({"name": payload.name, "cards": cards})
            validate_recipe(imported.cards, complete=False)
            return app.state.recipes.create(name=imported.name, cards=[card.model_dump(mode="json") for card in imported.cards])
    except BaseException as exc:
        for asset_id in assets:
            app.state.assets.delete(asset_id)
        for job_id in jobs:
            app.state.artifacts.delete_owned_for_job(job_id)
            app.state.jobs.delete(job_id)
            app.state.presets.clear_cover_for_job(job_id)
            app.state.covers.clear_for_job(job_id)
            shutil.rmtree(app.state.settings.artifacts_root / job_id, ignore_errors=True)
        if isinstance(exc, (KeyError, TypeError, ValueError, ValidationError, zipfile.BadZipFile, RuntimeError)):
            raise _invalid() from None
        raise
