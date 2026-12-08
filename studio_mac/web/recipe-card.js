(function (global) {
  'use strict';

  const StudioMac = global.StudioMac = global.StudioMac || {};

  function isPlaceholder(item) {
    return !!item && item.source === 'recipe_card' && !!item.from_card;
  }

  function inputFrom(item, role, slot) {
    if (isPlaceholder(item)) {
      return {role: role, from_card: item.from_card, slot: slot || role};
    }
    const input = {role: role, source: item.source, id: item.id, slot: slot || role};
    if (item.artifact_id) {
      input.artifact_id = item.artifact_id;
    } else if (item.source === 'job_artifact' || item.source === 'upload') {
      input.ordinal = Number(item.ordinal || 0);
    }
    if (item.name || item.label) input.label = item.name || item.label;
    return input;
  }

  function cardInputsFrom(picks, slots) {
    const inputs = [];
    (slots || []).forEach((slot) => {
      const role = typeof slot === 'string' ? slot : slot.role;
      const hint = typeof slot === 'string' ? slot : (slot.slot || slot.role);
      const items = (picks && picks[role]) || [];
      items.forEach((item) => inputs.push(inputFrom(item, role, hint)));
    });
    return inputs;
  }

  function typedReferences(refs, placeholders) {
    const entries = (refs || []).map((ref) => ({ref: ref}));
    (placeholders || []).slice().sort((left, right) =>
      Number(right.index) - Number(left.index)).forEach((item) => {
      const at = Math.max(0, Math.min(entries.length, Number(item.index) || 0));
      entries.splice(at, 0, {placeholder: item});
    });
    return entries.map((entry) => {
      if (entry.placeholder) {
        return inputFrom(entry.placeholder, 'reference_image', entry.placeholder.slot || 'extra');
      }
      const ref = entry.ref || {};
      const item = ref.job_id
        ? {source: 'job_artifact', id: ref.job_id, ordinal: ref.ordinal, label: ref.label}
        : {source: 'library_asset', id: ref.asset_id, label: ref.label};
      return inputFrom(item, 'reference_image', ref.slot || 'extra');
    });
  }

  StudioMac.recipeCard = {isPlaceholder: isPlaceholder, inputFrom: inputFrom,
    cardInputsFrom: cardInputsFrom, typedReferences: typedReferences};
})(window);
