"""The worlds the screen contracts are read in.

A world is the set of services a Mac publishes. The three worlds of a
single service are here: Grok alone, ChatGPT alone and Muse alone.
Nothing local is put into them. A Mac that has one cloud service has
one service, and a test that quietly adds the ComfyUI of this Mac to
such a world proves nothing about the cloud-only Mac it means to describe.

The service ids, the capabilities and the engine ids are the ones the
product publishes: ``xai_grok``, ``openai`` and ``meta_muse`` are the
names of the services, ``t2i`` and ``edit`` the names the registry
publishes for a picture, and the engines are the engines of the
services. The kinds are the kinds of the registry: ``api`` for a cloud
service and ``local`` for the one on this Mac.
"""

from __future__ import annotations


#: The cloud service of Grok: it makes pictures and clips, and it edits
#: a clip by words.
GROK = r"""
const GROK = [{
  id: 'xai_grok', label: 'Grok Imagine (xAI)', kind: 'api', state: 'active',
  configured: true, enabled: true, privacy_class: 'offbox_media',
  capabilities: [
    {id: 't2i', engines: [{id: 'default', label: 'Default', proven: true}]},
    {id: 'edit', engines: [{id: 'default', label: 'Default', proven: true}]},
    {id: 't2v', engines: [{id: 'standard', label: 'Standard', proven: true}]},
    {id: 'i2v', engines: [{id: 'standard', label: 'Standard', proven: true}]},
    {id: 'first_last', engines: [{id: 'standard', label: 'Standard', proven: true}]},
    {id: 'extend', engines: [{id: 'standard', label: 'Standard', proven: true}]},
    {id: 'restyle', engines: [{id: 'standard', label: 'Grok edit',
      flavor: 'Grok edit', proven: true}]},
    {id: 'refs', engines: [{id: 'standard', label: 'Standard', proven: true}]}
  ]
}];
"""


#: The cloud service of ChatGPT: it makes pictures and edits them.
CHATGPT = r"""
const CHATGPT = [{
  id: 'openai', label: 'ChatGPT', kind: 'api', state: 'active',
  configured: true, enabled: true, privacy_class: 'offbox_media',
  capabilities: [
    {id: 't2i', engines: [{id: 'openai_26s_medium', label: 'GPT Image 2.6', proven: true}]},
    {id: 'edit', engines: [{id: 'openai_26s_medium', label: 'GPT Image 2.6', proven: true}]}
  ]
}];
"""


#: The cloud service of Muse: it makes pictures, edits them, and cuts
#: one thing out of them.
MUSE = r"""
const MUSE = [{
  id: 'meta_muse', label: 'Muse (Meta)', kind: 'api', state: 'active',
  configured: true, enabled: true, privacy_class: 'offbox_media',
  capabilities: [
    {id: 't2i', engines: [{id: 'default', label: 'Default', proven: true}]},
    {id: 'edit', engines: [{id: 'default', label: 'Default', proven: true}]},
    {id: 'cutout', engines: [{id: 'sam_3_1', label: 'SAM 3.1', proven: true}]}
  ]
}];
"""


#: Venice makes clips and provides the retained cloud clip edits.
VENICE = r"""
const VENICE = [{
  id: 'venice', label: 'Venice', kind: 'api', state: 'active',
  configured: true, enabled: true, privacy_class: 'offbox_media',
  capabilities: [
    {id: 't2v', engines: [{id: 'wan-3-0', label: 'Wan 3.0', proven: true}]},
    {id: 'i2v', engines: [{id: 'wan-3-0', label: 'Wan 3.0', proven: true}]},
    {id: 'first_last', engines: [{id: 'kling-v3-standard', label: 'Kling v3', proven: true}]},
    {id: 'replace', engines: [
      {id: 'h3-recast', label: 'MiniMax H3 Recast', proven: true},
      {id: 'seedance-2-5-edit', label: 'Seedance 2.5 Edit', proven: true}]},
    {id: 'motion_ref', engines: [
      {id: 'kling-v3-standard-motion', label: 'Kling Motion', proven: true}]},
    {id: 'upscale', engines: [{id: 'topaz-2x', label: 'Topaz 2x', proven: true}]},
    {id: 'audio', engines: [{id: 'wan-2-6-sound', label: 'Wan 2.6 Sound', proven: true}]},
  ]
}];
"""


#: This Mac: the ComfyUI that is in the room. It edits a picture, and it makes
#: a picture or a clip bigger.
THIS_MAC = r"""
const THIS_MAC = [{
  id: 'local_comfy', label: 'This Mac', kind: 'local', state: 'active',
  configured: true, enabled: true, privacy_class: 'local_only',
  capabilities: [
    {id: 't2i', engines: [{id: 'turbo', label: 'Turbo', proven: true}]},
    {id: 'edit', engines: [{id: 'turbo', label: 'Turbo', proven: true}]},
    {id: 'image_upscale', engines: [
      {id: 'esrgan_2x', label: 'Real-ESRGAN 2x', proven: true},
      {id: 'esrgan_4x', label: 'Real-ESRGAN 4x', proven: true}]},
    {id: 'upscale', engines: [
      {id: 'esrgan_2x', label: 'Real-ESRGAN 2x', proven: true},
      {id: 'esrgan_4x', label: 'Real-ESRGAN 4x', proven: true}]}
  ]
}];
"""


#: The upscaler of the page: it is not a service, and it is the only
#: in-page tool that is a task of its own.
BROWSER = r"""
const BROWSER = [{
  id: 'browser_upscale', label: 'On-device browser upscale', kind: 'browser',
  state: 'active', configured: true, enabled: true, privacy_class: 'local_only',
  capabilities: [
    {id: 'browser_upscale', engines: [
      {id: 'balanced', label: 'Balanced', proven: true},
      {id: 'best', label: 'Best', proven: true}]},
    {id: 'upscale', engines: [
      {id: 'balanced', label: 'Balanced', flavor: 'On this Mac', proven: true},
      {id: 'best', label: 'Best', flavor: 'On this Mac', proven: true}]}
  ]
}];
"""


#: Every world of the tests, by name.
WORLDS = {
    "xai_grok": GROK,
    "openai": CHATGPT,
    "meta_muse": MUSE,
    "venice": VENICE,
    "local_comfy": THIS_MAC,
    "browser_upscale": BROWSER,
}
