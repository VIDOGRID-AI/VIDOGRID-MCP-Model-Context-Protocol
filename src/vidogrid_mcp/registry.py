"""Model registry: one entry per model, built from docs.vidogrid.ai (vidogrid-docs) and checked against the
vidogrid-backend User API routes (app/api/user_api/v1).

Adding a model means adding one entry here. Nothing else in the server changes.

Validation is deliberately permissive where the docs are ambiguous: the backend is the source of
truth, and a false local rejection is worse than a clear backend error.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from .client import VidoGridError

KINDS = ("image", "video", "extend")


@dataclass(frozen=True)
class Param:
    type: str  # "str" | "int" | "bool"
    description: str = ""
    choices: tuple | None = None
    min: int | None = None
    max: int | None = None
    default: Any = None  # sent when the caller omits it, only if always_send
    always_send: bool = False

    def describe(self) -> dict:
        out: dict[str, Any] = {"type": self.type}
        if self.description:
            out["description"] = self.description
        if self.choices is not None:
            out["choices"] = list(self.choices)
        if self.min is not None or self.max is not None:
            out["range"] = [self.min, self.max]
        if self.default is not None:
            out["default"] = self.default
        return out


@dataclass(frozen=True)
class Refs:
    """A reference-media slot: the backend form field, a cap, and whether it takes URLs or uuids."""
    field: str
    max: int | None = None
    min: int = 0


@dataclass(frozen=True)
class ModelSpec:
    id: str
    family: str
    kind: str
    endpoint: str  # path under /uapi/v1, or a full /uapi/v2/... path
    summary: str
    send_model: str | None = None  # value for the `model` form field; None = endpoint takes no model field
    params: dict[str, Param] = field(default_factory=dict)
    image_urls: Refs | None = None
    history: Refs | None = None  # uuids of previous generations (images, or the video to extend)
    video_urls: Refs | None = None
    audio_urls: Refs | None = None
    max_total_refs: int | None = None
    exclusive_refs: bool = False  # only one kind of reference (URLs OR history uuids) per request
    min_prompt_len: int = 1
    max_prompt_len: int | None = None
    takes_prompt: bool = True  # False: the route has no prompt field (e.g. Seedance draft upgrade)
    # Frames mode: when the option frame_mode[0] equals frame_mode[1], image URLs (or history uuids, if no URLs) go to
    # the single fields frame_fields (start, last) instead of the reference lists, and no other references are allowed.
    frame_fields: tuple[str, str] | None = None
    frame_mode: tuple[str, str] = ("mode", "frames")
    frame_urls_only: bool = False  # frames cannot be history uuids even though the model takes them as references
    frame_audio: bool = False  # reference audios may accompany the frames
    premium: bool = False
    pricing: str = ""  # how the charge is computed; the numbers come from the live price list (pricing.py)
    notes: str = ""
    # Name of the model in the public price list when it differs from send_model / id. The list holds one row per
    # `<price_name>` or `<price_name>_<mode>`.
    price_name: str | None = None
    # What one listed price buys when the list's own price_unit is misleading.
    price_per: str | None = None
    # Price list platform uapi charges this model from: "web" when the route looks prices up without a platform (the
    # backend's default, WEB) even though UAPI rows may exist. None = UAPI rows first, then WEB.
    price_platform: str | None = None
    # Name in the website's model visibility flags (availability.py) when it differs from send_model / id. Extend and
    # upgrade entries use the model they continue, so hiding a model also hides its extend.
    flag_name: str | None = None
    # Price-list row suffixes (`<price_name>_<suffix>`) this model can be charged at, when its own options do not name
    # them (e.g. Seedance speed tiers map to backend modes).
    price_modes: tuple[str, ...] | None = None

    # Rules that span several fields: called with (spec, form fields, image URLs, video URLs); may fill in a field.
    check: Callable[[ModelSpec, dict[str, Any], list[str], list[str]], None] | None = None

    def describe(self) -> dict:
        refs: dict[str, Any] = {}
        for label, r in (("reference_image_urls", self.image_urls), ("reference_history_uuids", self.history),
                         ("reference_video_urls", self.video_urls), ("reference_audio_urls", self.audio_urls)):
            if r:
                refs[label] = {"max": r.max, "min_required": r.min}
        return {
            "id": self.id, "family": self.family, "kind": self.kind, "summary": self.summary,
            "premium_plan_required": self.premium, "pricing": self.pricing or "see estimated_credit on submit",
            "options": {k: p.describe() for k, p in self.params.items()},
            "references": refs or "none supported",
            "notes": self.notes,
        }


# ---------------------------------------------------------------- helpers
def P(type, description="", choices=None, min=None, max=None, default=None, always_send=False):
    return Param(type, description, tuple(choices) if choices is not None else None, min, max, default, always_send)


ASPECT_RATIOS_6 = ("16:9", "9:16", "1:1", "3:4", "4:3", "21:9")
ASPECT_RATIOS_8 = ("1:1", "16:9", "9:16", "4:3", "3:4", "21:9", "3:2", "2:3")

_REGISTRY: dict[str, ModelSpec] = {}


def _add(spec: ModelSpec) -> None:
    assert spec.id not in _REGISTRY, spec.id
    _REGISTRY[spec.id] = spec


# ---------------------------------------------------------------- images: nano banana (/generate_image)
# Google serves only these three now; every other id (nano-banana-pro, nano-banana-2, imagen-pro...) gets
# 400 MODEL_NOT_SUPPORTED_BY_GOOGLE.
_NB_RATIOS_5 = ("1:1", "16:9", "9:16", "4:3", "3:4")
_NB_RATIOS_14 = _NB_RATIOS_5 + ("2:3", "3:2", "4:5", "5:4", "21:9", "1:4", "4:1", "1:8", "8:1")
for _m, _s, _res, _ratios in (
    ("nano-banana-2.1", "Nano Banana 2.1, balanced quality and price.", ("1K", "2K", "4K"), _NB_RATIOS_14),
    ("nano-banana-3", "Nano Banana 3, the newest, and the only one with 8K output.", ("1K", "2K", "4K", "8K"),
     _NB_RATIOS_14),
    ("nano-banana-2-lite", "Nano Banana 2 Lite, the fastest.", ("1K", "2K", "4K"), _NB_RATIOS_5),
):
    _add(ModelSpec(
        id=_m, family="nano-banana", kind="image", endpoint="/generate_image", send_model=_m, summary=_s,
        params={
            "aspect_ratio": P("str", choices=_ratios, default="1:1"),
            "resolution": P("str", "8K is slower and about 14MB per image." if "8K" in _res else "", choices=_res,
                            default="1K"),
            "output_format": P("str", choices=("png", "jpeg"), default="png"),
        },
        # Up to 5 reference image URLs (file_urls), and previous image generations as `ref_histories`.
        image_urls=Refs("file_urls", 5), history=Refs("ref_histories", 5),
        pricing="Flat price per image, by resolution.",
        price_platform="web",
        notes="Available on the free trial plan. Reference images: JPEG/PNG/WebP/HEIC/AVIF up to 20MB each; "
              "at most 5 image URLs.",
    ))

# ---------------------------------------------------------------- images: others
# /uapi/v2/imagen/grok: same model and price as v1, but ref_images takes up to 5 previous image generations in order.
_add(ModelSpec(
    id="grok-image", family="grok", kind="image", endpoint="/uapi/v2/imagen/grok", premium=True,
    summary="Grok image generation at 1K or 2K, up to 6 images per request.",
    params={
        "orientation": P("str", "landscape 16:9, portrait 9:16, square 1:1, vertical 2:3, horizontal 3:2.",
                         choices=("landscape", "portrait", "square", "vertical", "horizontal"), default="landscape"),
        "num_result": P("int", "Number of images (each is charged).", min=1, max=6, default=1),
        "resolution": P("str", choices=("1k", "2k"), default="1k"),
    },
    history=Refs("ref_images", 5),
    pricing="Flat price per image, by resolution.",
    notes="Paid plans only. References are previous image generations (reference_history_uuids, up to 5, used in "
          "order). Image URLs and uploaded files are not accepted as references by this model.",
))
_add(ModelSpec(
    id="gpt-image-2", family="gpt-image", kind="image", endpoint="/imagen/gpt-image-2", premium=True,
    summary="GPT Image 2: quality tiers low/medium/high, up to 12K.",
    params={
        "mode": P("str", "Quality tier.", choices=("low", "medium", "high"), default="low"),
        "resolution": P("str", "Above 4K depends on the provider in use; the backend rejects what it cannot do.",
                        choices=("1K", "2K", "4K", "8K", "10K", "12K"), default="2K"),
        "aspect_ratio": P("str", choices=ASPECT_RATIOS_8, default="1:1"),
    },
    history=Refs("ref_history", 1), price_platform="web",
    pricing="Flat price per image, by quality tier and resolution.",
    notes="Premium plan only (GPT_IMAGE_2_PREMIUM_PLAN_REQUIRED otherwise). Reference: one previous image generation "
          "uuid; image URLs are not accepted.",
))
_add(ModelSpec(
    id="gpt-image-2.5", family="gpt-image", kind="image", endpoint="/imagen/gpt-image-2.5", premium=True,
    summary="GPT Image 2.5: flat-rate image generation and editing.",
    params={"aspect_ratio": P("str", choices=ASPECT_RATIOS_8, default="1:1")},
    history=Refs("ref_history", 1), pricing="Flat rate per image.",
    notes="Premium plan only. No mode/resolution/background options. No reference image URLs: only a previous "
          "image generation uuid.",
))
for _m, _s in (("gpt-image-2.6-flare", "GPT Image 2.6 Flare: five quality tiers up to max, up to 12K."),
               ("gpt-image-2.6-sunburst", "GPT Image 2.6 Sunburst: the alternate 2.6 style, same options as Flare.")):
    _add(ModelSpec(
        id=_m, family="gpt-image", kind="image", endpoint=f"/imagen/{_m}", summary=_s,
        params={
            "mode": P("str", "Quality tier.", choices=("low", "medium", "high", "xhigh", "max"), default="low"),
            "resolution": P("str", choices=("1K", "2K", "4K", "8K", "10K", "12K"), default="1K"),
            "aspect_ratio": P("str", choices=ASPECT_RATIOS_8, default="1:1"),
        },
        history=Refs("ref_history", 1), price_platform="api",
        pricing="Flat price per image, by quality tier and resolution.",
        notes="Available on every plan. Reference: one previous image generation uuid; image URLs are not accepted.",
    ))
_add(ModelSpec(
    id="vela-ai-image", family="vela", kind="image", endpoint="/imagen/vela", premium=True,
    summary="Vela AI image: up to 4 variants from text, or edit one reference image.",
    params={
        "orientation": P("str", choices=("portrait", "vertical", "landscape", "square"), default="portrait"),
        "resolution": P("str", choices=("480p", "720p"), default="480p"),
    },
    image_urls=Refs("file_url", 1), history=Refs("ref_history", 1), exclusive_refs=True,
    pricing="Flat price per request.",
    notes="Paid plans only. At most ONE reference: an image URL or a previous image generation uuid, not both. "
          "Reference image: png/jpg/webp, max 10MB.",
))
_add(ModelSpec(
    id="muse-ai-image", family="muse", kind="image", endpoint="/imagen/muse", premium=True,
    summary="Muse AI image: one image from text, or guided by up to 10 reference images.",
    params={"orientation": P("str", choices=("landscape", "portrait", "square"), default="landscape")},
    image_urls=Refs("file_urls", 10), history=Refs("ref_history", 1), max_total_refs=10, price_name="meta-ai-image",
    pricing="Flat rate per image.",
    notes="Paid plans only. Up to 10 references in total: at most one previous image generation uuid (used first), "
          "then image URLs. PNG/JPG/WebP, 10MB each.",
))

# ---------------------------------------------------------------- video: Veo / Omni (/video-gen/veo)
# Google serves only these two now; every other Veo/Omni id gets 400 MODEL_NOT_SUPPORTED_BY_GOOGLE.
def _check_veo(spec: ModelSpec, fields: dict[str, Any], images: list[str], videos: list[str]) -> None:
    """Rules across fields that the backend does not check on submit, so the job would only fail later."""
    if videos:
        if fields.setdefault("mode_image", "ingredient") != "ingredient":
            raise VidoGridError(f"{spec.id}: a reference video needs mode_image='ingredient'.")
    elif fields.get("mode_image", "frame") == "frame":
        if len(images) > 2:
            raise VidoGridError(f"{spec.id} in frame mode takes at most 2 images (start frame, end frame). "
                                "For 3 images use mode_image='ingredient'.")
        if len(images) == 2 and fields.get("duration", 0) > 10:
            raise VidoGridError(f"{spec.id}: duration can be at most 10 seconds with both a start and an end frame.")


for _m, _s, _dur, _vid, _price, _note in (
    ("veo-3.1-lite", "Veo 3.1 Lite: 4, 6 or 8s with synchronized audio, start/end frames or reference images.",
     P("int", "Seconds.", choices=(4, 6, 8), default=8), None,
     "Flat price per video, by resolution; higher with reference images than from text alone.", ""),
    ("omni-1.2-flash", "Omni 1.2 Flash: any length from 3 to 15s, start/end frames, reference images, or editing a video.",
     P("int", "Seconds; at most 10 when both a start and an end frame are given.", min=3, max=15, default=8),
     Refs("ref_videos", 1), "Price by duration; editing a video has its own flat price.",
     " One reference video (MP4/WebM/MOV, max 50MB and 30s) is edited to follow the prompt: ingredient mode only, and "
     "the result keeps that video's length, up to 15s. 1080p is upscaled from 720p."),
):
    _add(ModelSpec(
        id=_m, family="veo", kind="video", endpoint="/video-gen/veo", send_model=_m, summary=_s,
        params={
            "resolution": P("str", choices=("720p", "1080p"), default="720p"),
            "duration": _dur,
            "aspect_ratio": P("str", choices=("16:9", "9:16"), default="16:9"),
            "mode_image": P("str", "frame = start/end frame images (1-2); ingredient = style/content images (1-3).",
                            choices=("frame", "ingredient"), default="frame"),
        },
        image_urls=Refs("ref_images", 3), video_urls=_vid, check=_check_veo,
        pricing=_price,
        price_platform="web",
        notes="In frame mode, send images in order: start frame first, end frame second. Reference images: "
              "JPEG/PNG/WebP/HEIC/AVIF, 20MB each." + _note,
    ))
_add(ModelSpec(
    id="veo-extend", family="veo", kind="extend", endpoint="/video-extend/veo",
    summary="Continue a veo-3.1-lite or omni-1.2-flash video from its last frame. Model, aspect ratio and "
            "resolution are inherited.",
    notes="Videos made with any other Veo or Omni model can no longer be extended.",
    history=Refs("ref_history", 1, min=1),
    pricing="Charged the original video's model price (call describe_model on that model).", price_platform="web",
))

# ---------------------------------------------------------------- video: Grok Imagine
_GROK_MODES = P("str", "custom/normal are standard; extremely-crazy is 'Fun', extremely-spicy-or-crazy is 'Spicy'.",
                choices=("custom", "normal", "extremely-crazy", "extremely-spicy-or-crazy"), default="custom")
_GROK_ASPECT = P("str", choices=("landscape", "portrait", "square", "3:2", "2:3"), default="landscape")
_GROK_RES = P("str", choices=("480p", "720p", "1080p"), default="480p")
_GROK_REF_NOTE = ("Use ONE reference method per request: image URLs (reference_image_urls) OR generated image uuids "
                  "(reference_history_uuids takes the image_uuids that get_generation returns, not job uuids).")
_GROK_15_DURATIONS = (4, 5, 6, 7, 8, 9, 10, 15)
_GROK_LITE_DURATIONS = (6, 10, 15)
# /uapi/v2 adds real first/last frames (image_mode=frame) next to ingredient images. Lite exists on v1 only.
_add(ModelSpec(
    id="grok-imagine-video-1.5", family="grok", kind="video", endpoint="/uapi/v2/video-gen/grok-imagine-video-1.5",
    premium=True, summary="Grok Imagine Video 1.5: 4-10s or 15s, first/last frame or up to 5 ingredient images.",
    params={"image_mode": P("str", "frame = 1-2 images are the first and last frame; ingredient = up to 5 images "
                                   "guide subject and style (refer to them as @image1, @image2...).",
                            choices=("frame", "ingredient"), default="frame", always_send=True),
            "duration": P("int", choices=_GROK_15_DURATIONS, default=6), "resolution": _GROK_RES,
            "aspect_ratio": _GROK_ASPECT, "mode": _GROK_MODES, "skip_audio": P("bool", "True = silent video.")},
    image_urls=Refs("file_urls", 5), history=Refs("ref_images", 5), exclusive_refs=True,
    frame_fields=("first_frame", "last_frame"), frame_mode=("image_mode", "frame"),
    pricing="Flat price per clip, by resolution x duration.",
    notes="Paid plans only. 1080p only for text-to-video or a single first frame. " + _GROK_REF_NOTE,
))
_add(ModelSpec(
    id="grok-imagine-video-1.5-lite", family="grok", kind="video", endpoint="/video-gen/grok-imagine-video-1.5-lite",
    premium=True, summary="Grok Imagine Video 1.5 Lite: text-to-video or one image animated.",
    params={"duration": P("int", choices=_GROK_LITE_DURATIONS, default=6), "resolution": _GROK_RES,
            "aspect_ratio": _GROK_ASPECT, "mode": _GROK_MODES, "skip_audio": P("bool", "True = silent video.")},
    image_urls=Refs("file_urls", 1), history=Refs("ref_images", 1), exclusive_refs=True,
    pricing="Flat price per clip, by resolution x duration.",
    notes="Paid plans only. " + _GROK_REF_NOTE,
))
for _m, _durs in (("grok-imagine-video-1.5", _GROK_15_DURATIONS), ("grok-imagine-video-1.5-lite", _GROK_LITE_DURATIONS)):
    _add(ModelSpec(
        id=f"{_m}-extend", family="grok", kind="extend", endpoint=f"/video-extend/{_m}", premium=True,
        summary=f"Continue a {_m} video. Omitted options inherit from the original; aspect ratio always does.",
        params={"duration": P("int", choices=_durs), "resolution": P("str", choices=("480p", "720p", "1080p")),
                "mode": P("str", _GROK_MODES.description, choices=_GROK_MODES.choices), "skip_audio": P("bool")},
        history=Refs("ref_history", 1, min=1),
        pricing=f"Same as {_m}.", price_name=_m, flag_name=_m,
    ))

# ---------------------------------------------------------------- video: Seedance 2 (/video-gen/seedance-v2)
# The public v2 route takes these names and maps (model, mode, speed) to the backend's internal ids
# (app/helpers/seedance_model_names.py). When the Seedance Plus provider is switched on, the backend moves a run to the
# model's *-plus twin by itself, so one entry here covers both; limits below are the larger (Plus) ones and the
# backend rejects what the provider in use cannot do. Plus runs cap prompts at 4000 characters on 2.0, 15000 on 2.5.
# sd-2 / sd-2.5 are retired (400 "no longer available").
_SD_ASPECT = P("str", choices=ASPECT_RATIOS_6, default="16:9")
_SD_NOTE = ("Paid plans only. References are URLs (upload your own files with upload_media). Reference videos: mp4/webm, "
            "max 60MB; audios: mp3/wav, max 60MB, 30s total. Images max 15MB. Cannot be extended once the run used "
            "Seedance Plus (the default provider can change). Charged per second of video.")
_SD_FRAMES = ("Use options.mode='frames' with 1-2 reference_image_urls (start frame, then last frame), or "
              "mode='omni' for reference images, videos and audios. ")
for (_m, _s, _modes, _speeds, _res, _dur, _imgs, _vids, _auds, _total, _price, _pmodes, _flag) in (
    ("seedance-2.0", "Seedance 2.0: start/end frames or multi-reference (omni), 4-15s, up to 4K.",
     ("omni", "frames"), ("vip", "slow"), ("480p", "720p", "1080p", "4k"), (4, 15), 9, 3, 3, 12,
     "seedance-2-omni", ("pro", "pro-vip"), "seedance-2-omni"),
    ("seedance-2.0-fast", "Seedance 2.0 Fast: quicker and cheaper, 4-15s, 720p.",
     ("omni", "frames"), ("vip", "slow"), ("480p", "720p"), (4, 15), 9, 3, 3, 12,
     "seedance-2-omni", ("fast", "fast-vip"), "seedance-2-omni"),
    ("seedance-2.0-mini", "Seedance 2.0 Mini: the cheapest Seedance 2.0, 4-15s.",
     None, ("vip", "slow"), ("480p", "720p"), (4, 15), 9, 3, 3, 12,
     "seedance-2-mini", ("business_mini", "business_mini_vip"), "seedance-2-mini"),
    ("seedance-2.5-omni", "Seedance 2.5: multi-reference video up to 30s and 4K.",
     ("omni", "frames"), ("vip", "slow", "svip"), ("480p", "720p", "1080p", "4k"), (4, 30), 30, 10, 10, 50,
     "seedance-2-5-omni", ("cheap", "pro-vip", "official"), "seedance-2-5-omni"),
    ("seedance-2.5-flash", "Seedance 2.5 Flash: fast multi-reference video up to 30s.",
     None, ("vip", "slow"), ("480p", "720p"), (4, 30), 10, 5, 5, None,
     "seedance-2-5-flash", ("cheap", "vip"), "seedance-2-5-flash"),
    ("seedance-2.5-draft", "Seedance 2.5 Draft: cheap 480p preview, upgradable to 1080p/4K later.",
     None, ("vip",), ("480p",), (4, 30), 30, 10, 10, 50,
     "seedance-2-5-draft", ("pro-vip",), "seedance-2-5-draft"),
):
    _params = {
        "speed": P("str", "Queue tier: vip (default), slow (cheaper, longer wait)" +
                   (", svip (official, priciest)." if "svip" in _speeds else "."), choices=_speeds, default="vip"),
        "resolution": P("str", choices=_res, default=_res[0] if len(_res) == 1 else "720p",
                        always_send=len(_res) == 1),
        "duration": P("int", "Seconds.", min=_dur[0], max=_dur[1], default=5),
        "aspect_ratio": _SD_ASPECT,
    }
    if _modes:
        # Required by the backend for 2.0 / 2.0-fast; 2.5-omni defaults to omni. Frames on 2.5-omni needs Plus.
        _params = {"mode": P("str", "omni = reference images/videos/audios; frames = start/last frame images.",
                             choices=_modes, default="omni", always_send=True), **_params}
    _add(ModelSpec(
        id=_m, family="seedance", kind="video", endpoint="/video-gen/seedance-v2", send_model=_m, summary=_s,
        premium=True, params=_params,
        image_urls=Refs("reference_images", _imgs), video_urls=Refs("reference_videos", _vids),
        audio_urls=Refs("reference_audios", _auds), max_total_refs=_total,
        frame_fields=("start_frame", "last_frame") if _modes else None,
        max_prompt_len=4000 if _m.startswith("seedance-2.0") else 15000,
        price_name=_price, price_modes=_pmodes, price_platform="web", flag_name=_flag,
        pricing="Per second of video, by resolution and speed tier; reference videos add a surcharge.",
        notes=(_SD_FRAMES if _modes else "") + _SD_NOTE,
    ))
# Seedance 2.6 and HappyWan: one queue each, so no speed option; mode defaults to omni.
_SD_MODE = P("str", "omni = reference images/videos/audios; frames = 1-2 reference_image_urls are the start frame, "
                    "then the last frame.", choices=("omni", "frames"), default="omni", always_send=True)
_SD26_NOTE = "Images at least 300x300px, ratio 1:2.5 to 2.5:1, max 15MB. Videos mp4/webm, audios mp3/wav, 30s each."
_HW_NOTE = ("Images at least 240x240px. Videos mp4/mov and audios mp3/wav/m4a: 2-45s each, 45s in total per type. "
            "Takes 5-20 minutes, longer at 1080p.")
for _m, _s, _res, _max_s, _imgs, _vids, _auds, _total, _prompt, _price, _flag, _note in (
    ("seedance-2.6", "Seedance 2.6: the newest Seedance, with sound, 4-30s up to 4K, frames or multi-reference.",
     ("720p", "1080p", "4k"), 30, 30, 10, 10, 50, 15000, "seedance-2-6-plus_standard", "seedance-2-6-plus", _SD26_NOTE),
    ("seedance-2.6-flash", "Seedance 2.6 Flash: faster and cheaper 2.6, with sound, 4-30s up to 1080p.",
     ("480p", "720p", "1080p"), 30, 10, 5, 5, None, 15000, "seedance-2-6-flash-plus_standard",
     "seedance-2-6-flash-plus", _SD26_NOTE),
    ("happywan", "HappyWan: video with sound, 4-45s up to 1080p, frames or up to 50 reference images.",
     ("480p", "720p", "1080p"), 45, 50, 10, 10, None, 20000, "happywan_standard", "happywan", _HW_NOTE),
    ("happywan-prime", "HappyWan Prime: higher quality HappyWan, same options.",
     ("480p", "720p", "1080p"), 45, 50, 10, 10, None, 20000, "happywan-prime_standard", "happywan-prime", _HW_NOTE),
):
    _add(ModelSpec(
        id=_m, family="happywan" if _m.startswith("happywan") else "seedance", kind="video",
        endpoint="/video-gen/seedance-v2", send_model=_m, summary=_s, premium=True,
        params={
            "mode": _SD_MODE,
            "resolution": P("str", choices=_res, default="720p"),
            "duration": P("int", "Seconds.", min=4, max=_max_s, default=5),
            "aspect_ratio": P("str", "Ignored with a start frame: the video follows that image.",
                              choices=ASPECT_RATIOS_6, default="16:9"),
        },
        image_urls=Refs("reference_images", _imgs), video_urls=Refs("reference_videos", _vids),
        audio_urls=Refs("reference_audios", _auds), max_total_refs=_total, max_prompt_len=_prompt,
        frame_fields=("start_frame", "last_frame"), price_name=_price, price_platform="web", flag_name=_flag,
        pricing="Per second of video, by resolution; reference videos add a surcharge.",
        notes="Paid plans only. References are URLs; refer to them in the prompt by position (image 1, video 2). "
              "Reference audio needs a reference image or video. Cannot be extended. " + _note,
    ))
_add(ModelSpec(
    id="seedance-extend", family="seedance", kind="extend", endpoint="/video-extend/seedance", premium=True,
    summary="Continue a Seedance video from its last frame. Model, aspect ratio, duration and resolution are inherited.",
    history=Refs("ref_history", 1, min=1), flag_name="seedance-2-omni", price_platform="web",
    pricing="Charged the original video's model price for the same duration.",
    notes="Videos that ran on Seedance Plus (model name ending in -plus) cannot be extended.",
))
_add(ModelSpec(
    id="seedance-2.5-draft-upgrade", family="seedance", kind="extend", endpoint="/video-gen/seedance/upgrade-draft",
    premium=True, takes_prompt=False,
    summary="Re-render a completed seedance-2.5-draft video at 1080p or 4K with the same prompt and settings.",
    params={"resolution": P("str", choices=("1080p", "4k"), default="1080p")},
    history=Refs("ref_history", 1, min=1), flag_name="seedance-2-5-draft", price_name="seedance-2-5-draft",
    price_modes=("pro-vip",), price_platform="web",
    pricing="Per second of the draft, at the target resolution.",
    notes="Only 480p drafts made with seedance-2.5-draft on the default provider (model name seedance-2-5-draft, not "
          "-plus). Each draft can be upgraded once; a failed upgrade can be retried. No prompt needed.",
))

# ---------------------------------------------------------------- video: Kling (/video-gen/kling)
# From vidogrid-backend app/api/user_api/v1/video/kling.py and vidogrid-common kling_rules.py (no public docs page).
# References are URLs (ref_images / ref_videos); the uapi route does not take history uuids. Charged per second, from
# the WEB price rows. Not offered: kling-video-lipsync and Kling 2.1 (retired: the backend refuses them) and Kling
# extend (not on the website).
_KL_ASPECT = P("str", choices=("16:9", "9:16", "1:1"), default="16:9")
_KL_MODE_IMAGE = P("str", "frame = images are the start (and end) frame; ingredient = images are subject/style "
                   "references (mention them in the prompt as @image1, @image2...).",
                   choices=("frame", "ingredient"), default="frame")
_KL_NOTE = "Paid plans only. Reference images max 15MB; reference videos max 50MB and 30s."
_KL_MOTION_NOTE = ("Needs exactly one subject image and one motion reference video; the clip copies the video's "
                   "motion and lasts as long as it (charged per second of the reference video). ")


def _kling(id, summary, params, *, images=None, videos=None, notes="", pricing="Per second of video, by mode.",
           **extra):
    _add(ModelSpec(
        id=id, family="kling", kind="video", endpoint="/video-gen/kling", send_model=id, summary=summary,
        premium=True, params=params, image_urls=images, video_urls=videos, price_platform="web",
        pricing=pricing, notes=(notes + " " + _KL_NOTE).strip(), **extra,
    ))


def _check_kling45(spec: ModelSpec, fields: dict[str, Any], images: list[str], videos: list[str]) -> None:
    if fields.get("mode_image", "frame") == "frame" and len(images) > 2:
        raise VidoGridError(f"{spec.id} in frame mode takes at most 2 images (start frame, end frame). For up to 10 "
                           "reference images use mode_image='ingredient'.")


_kling("kling-video-4-5-preview", "Kling 4.5 Preview: the newest Kling, 3-45s, start/end frames or up to 10 references.",
       {"mode": P("str", "The resolution. A 480p video is a draft you can upgrade to 1080p later.",
                  choices=("480p", "1080p"), default="480p", always_send=True),
        "duration": P("int", "Seconds.", min=3, max=45, default=5),
        "aspect_ratio": P("str", "Ignored with a start frame: the video follows that image.", choices=ASPECT_RATIOS_6,
                          default="16:9"),
        "mode_image": _KL_MODE_IMAGE},
       images=Refs("ref_images", 10), max_prompt_len=10000, check=_check_kling45,
       notes="Frame mode: 1-2 images. Ingredient mode: up to 10. No reference videos. Upgrade a finished 480p draft "
             "with extend_video(model='kling-video-4-5-draft-upgrade').")
_add(ModelSpec(
    id="kling-video-4-5-draft-upgrade", family="kling", kind="extend", endpoint="/video-gen/kling/upgrade-draft",
    premium=True, takes_prompt=False,
    summary="Re-render a completed 480p kling-video-4-5-preview video at 1080p with the same prompt and settings.",
    params={"resolution": P("str", choices=("1080p",), default="1080p")},
    history=Refs("ref_history", 1, min=1), flag_name="kling-video-4-5-preview", price_name="kling-video-4-5-preview",
    price_modes=("1080p",), price_platform="web", pricing="Per second of the draft, at the 1080p price.",
    notes="Paid plans only. No prompt needed. Each draft can be upgraded once, within 14 days.",
))
_kling("kling-video-4-0", "Kling 4.0: 3-30s at 720p/1080p, frames, up to 10 references and 2 reference videos.",
       {"mode": P("str", "The resolution.", choices=("720p", "1080p"), default="720p", always_send=True),
        "duration": P("int", "Seconds.", min=3, max=30, default=5), "aspect_ratio": _KL_ASPECT,
        "mode_image": _KL_MODE_IMAGE},
       images=Refs("ref_images", 10), videos=Refs("ref_videos", 2),
       notes="With a reference video, all images become references (no start/end frames). Reference videos add a "
             "surcharge.")
_kling("kling-video-4-0-flash", "Kling 4.0 Flash: faster and cheaper 4.0, 3-20s at 720p.",
       {"mode": P("str", "The resolution.", choices=("720p",), default="720p", always_send=True),
        "duration": P("int", "Seconds.", min=3, max=20, default=5), "aspect_ratio": _KL_ASPECT,
        "mode_image": _KL_MODE_IMAGE},
       images=Refs("ref_images", 10), videos=Refs("ref_videos", 2),
       notes="Frame mode uses the first image as the start frame. Reference videos (max 20s) add a surcharge.")
_kling("kling-video-3-0", "Kling 3.0: 3-15s up to 4K, start/end frames or up to 7 references.",
       {"mode": P("str", "Quality tier and resolution.", choices=(
            "standard_720", "standard_1080", "standard_4K", "professional_720", "professional_1080",
            "professional_4K"), default="standard_720", always_send=True),
        "duration": P("int", "Seconds.", min=3, max=15, default=5), "aspect_ratio": _KL_ASPECT,
        "mode_image": _KL_MODE_IMAGE},
       images=Refs("ref_images", 7), notes="Frame mode: 1-2 images (start, end). Ingredient mode: up to 7.",
       pricing="Per second of video, by tier (standard/professional) and resolution.")
_kling("kling-video-2-6", "Kling 2.6: 5 or 10s, optional native audio (professional_audio).",
       {"mode": P("str", choices=("standard", "professional", "professional_audio"), default="standard"),
        "duration": P("int", choices=(5, 10), default=5, always_send=True), "aspect_ratio": _KL_ASPECT},
       images=Refs("ref_images", 1), notes="Optional start-frame image.")
_kling("kling-video-2-5", "Kling 2.5: 5 or 10s; relax mode is the cheapest Kling (5s only).",
       {"mode": P("str", choices=("relax", "standard", "professional"), default="standard"),
        "duration": P("int", "relax mode: 5 only.", choices=(5, 10), default=5, always_send=True),
        "aspect_ratio": _KL_ASPECT},
       images=Refs("ref_images", 1), notes="Optional start-frame image.")
_kling("kling-video-3-0-edit", "Kling 3.0 Edit: change an existing video with a prompt and optional images.",
       {"mode": P("str", "standard = 720p, professional = 1080p.", choices=("standard", "professional"),
                  default="standard"), "aspect_ratio": _KL_ASPECT},
       images=Refs("ref_images", 4), videos=Refs("ref_videos", 1, min=1),
       notes="Needs the video to edit (max 30s); the result lasts as long as it and is charged per second of it.")
for _m, _s, _modes in (
    ("kling-video-motion-4", "Kling Motion 4: animate a subject image with the motion of a reference video.",
     P("str", "The resolution.", choices=("720p", "1080p"), default="720p", always_send=True)),
    ("kling-video-motion-3", "Kling Motion 3: animate a subject image with the motion of a reference video.",
     P("str", "standard = 720p, professional = 1080p.", choices=("standard", "professional"), default="standard")),
    ("kling-video-motion", "Kling Motion: the cheapest motion transfer.",
     P("str", "standard = 720p, professional = 1080p.", choices=("standard", "professional"), default="standard")),
):
    _kling(_m, _s, {"mode": _modes}, images=Refs("ref_images", 1, min=1), videos=Refs("ref_videos", 1, min=1),
           notes=_KL_MOTION_NOTE, pricing="Per second of the reference video, by mode.")

# ---------------------------------------------------------------- video: Flux / MiniMax (no public docs page)
# The backend defaults (mode=fast, duration=4) are invalid for both, so mode and duration are always sent.
_add(ModelSpec(
    id="flux-3", family="flux", kind="video", endpoint="/video-gen/flux", send_model="flux-3", premium=True,
    summary="Flux 3 (Black Forest Labs): 5-20s video at 720p/1080p, up to 10 reference images.",
    params={
        "mode": P("str", "Required by the backend.", choices=("vip",), default="vip", always_send=True),
        "duration": P("int", "Seconds.", min=5, max=20, default=5, always_send=True),
        "resolution": P("str", choices=("720p", "1080p"), default="720p"),
        "aspect_ratio": P("str", choices=("16:9", "9:16", "1:1", "3:4", "4:3", "2:1", "21:9"), default="16:9"),
    },
    image_urls=Refs("ref_images", 10), price_platform="web", price_modes=("vip",),
    pricing="Per second of video, by resolution.",
    notes="Paid plans only. Reference images max 15MB. No reference videos or audio.",
))
_add(ModelSpec(
    id="minimax-h3", family="minimax", kind="video", endpoint="/video-gen/minimax", send_model="minimax-h3",
    premium=True, summary="MiniMax H3: 5-15s 2K video with image, video and audio references.",
    params={
        "mode": P("str", "Required by the backend.", choices=("standard",), default="standard", always_send=True),
        "duration": P("int", "Seconds.", min=5, max=15, default=5, always_send=True),
        "aspect_ratio": P("str", choices=ASPECT_RATIOS_6, default="16:9"),
    },
    image_urls=Refs("ref_images", 9), video_urls=Refs("ref_videos", 2), audio_urls=Refs("ref_audios", 2),
    max_total_refs=13, price_platform="web", price_modes=("standard",),
    pricing="Per second of video.",
    notes="Paid plans only. Up to 13 references in total. Images max 15MB; videos mp4/webm and audios mp3/wav, "
          "each max 60MB and 15s. Output is 2K.",
))

# ---------------------------------------------------------------- video: Vela / Muse
_add(ModelSpec(
    id="vela-ai-video", family="vela", kind="video", endpoint="/video-gen/vela", send_model="vela-ai-video",
    premium=True, summary="Vela AI video: 5s clips from text or up to 12 reference images.",
    params={
        "orientation": P("str", choices=("portrait", "vertical", "landscape", "square"), default="portrait"),
        "resolution": P("str", choices=("480p", "720p"), default="480p"),
        "duration": P("int", choices=(5,), default=5),
    },
    image_urls=Refs("file_urls", 12), history=Refs("ref_history", 1), max_total_refs=12,
    pricing="Flat price per video.",
    notes="Paid plans only. Up to 12 references in total (image URLs plus at most one previous image generation "
          "uuid). The first image is the start frame, the second the end frame. png/jpg/webp, 10MB each.",
))
_add(ModelSpec(
    id="muse-ai-video", family="muse", kind="video", endpoint="/video-gen/muse", send_model="muse-ai-video",
    premium=True, summary="Muse AI video: always 10s, text-to-video or reference images. Takes 1-5 min.",
    params={
        "orientation": P("str", choices=("portrait", "vertical", "landscape", "square"), default="portrait"),
        "duration": P("int", choices=(10,), default=10),
    },
    image_urls=Refs("file_urls", 10), history=Refs("ref_history", 1),
    pricing="Flat price per video.",
    notes="Paid plans only. Image URLs plus at most one previous image generation uuid. Resolution is fixed.",
))


def _check_muse2(spec: ModelSpec, fields: dict[str, Any], images: list[str], videos: list[str]) -> None:
    n = len(images) + len(fields.get("ref_history", []))
    if videos and n:
        raise VidoGridError(f"{spec.id} takes reference images or reference videos, not both.")
    if n > 10:
        raise VidoGridError(f"{spec.id} accepts at most 10 reference images in total.")


_add(ModelSpec(
    id="muse-2", family="muse", kind="video", endpoint="/video-gen/muse-2", premium=True,
    summary="Muse 2: 3-30s at 720p with audio, from text, start/end frames, or image, video and audio references.",
    params={
        "orientation": P("str", choices=("portrait", "vertical", "landscape", "square"), default="portrait"),
        "duration": P("int", "Seconds.", min=3, max=30, default=10),
        "image_mode": P("str", "frame = 1-2 reference_image_urls are the start and end frame; ingredient = images are "
                               "references. Omitted: one image is the start frame, several are references.",
                        choices=("frame", "ingredient")),
    },
    image_urls=Refs("file_urls", 10), history=Refs("ref_history", 1), video_urls=Refs("ref_videos", 5),
    audio_urls=Refs("ref_audios", 5), frame_fields=("first_frame", "last_frame"), frame_mode=("image_mode", "frame"),
    frame_urls_only=True, frame_audio=True, flag_name="muse-2", max_prompt_len=32000, check=_check_muse2,
    price_per="started block",
    pricing="One listed price per started block of duration_s seconds (a 12s video is 3 blocks of 5s).",
    notes="Paid plans only. Up to 10 images in total (image URLs plus at most one previous image generation uuid), or "
          "up to 5 videos, not both; up to 5 audios with either. Images max 10MB, videos and audios max 50MB. Takes 1-5+ min.",
))


# ---------------------------------------------------------------- public API
def all_models() -> list[ModelSpec]:
    return list(_REGISTRY.values())


def get_model(model_id: str, kind: str | tuple | None = None) -> ModelSpec:
    spec = _REGISTRY.get(model_id)
    if spec is None:
        raise VidoGridError(f"Unknown model '{model_id}'. Call list_models to see valid ids.")
    kinds = (kind,) if isinstance(kind, str) else kind
    if kinds and spec.kind not in kinds:
        hint = {"image": "generate_image", "video": "generate_video", "extend": "extend_video"}[spec.kind]
        raise VidoGridError(f"'{model_id}' is a {spec.kind} model. Use {hint} instead.")
    return spec


def _coerce(name: str, p: Param, value: Any) -> Any:
    if p.type == "int":
        if isinstance(value, bool) or not isinstance(value, (int, float, str)):
            raise VidoGridError(f"Option '{name}' must be an integer.")
        try:
            value = int(value)
        except ValueError:
            raise VidoGridError(f"Option '{name}' must be an integer.") from None
    elif p.type == "bool":
        if isinstance(value, str):
            value = value.strip().lower() in ("true", "1", "yes")
        value = bool(value)
    else:
        value = str(value)
    if p.choices is not None and value not in p.choices:
        raise VidoGridError(f"Option '{name}' must be one of {list(p.choices)}, got {value!r}.")
    if p.min is not None and value < p.min or p.max is not None and value > p.max:
        raise VidoGridError(f"Option '{name}' must be between {p.min} and {p.max}, got {value}.")
    return value


def _check_refs(label: str, refs: Refs | None, values: list[str] | None, model: str) -> list[str]:
    values = [v for v in (values or []) if v]
    if refs is None:
        if values:
            raise VidoGridError(f"{model} does not support {label}. Call describe_model('{model}') for details.")
        return []
    if refs.max is not None and len(values) > refs.max:
        raise VidoGridError(f"{model} accepts at most {refs.max} {label}, got {len(values)}.")
    if len(values) < refs.min:
        raise VidoGridError(f"{model} requires at least {refs.min} {label}.")
    return values


def build_request(
    spec: ModelSpec, prompt: str, options: dict[str, Any] | None = None, *,
    image_urls: list[str] | None = None, history_uuids: list[str] | None = None,
    video_urls: list[str] | None = None, audio_urls: list[str] | None = None,
) -> tuple[str, dict[str, Any]]:
    """Validate a call against the spec and return (endpoint, form fields). Raises VidoGridError."""
    prompt = (prompt or "").strip()
    if spec.takes_prompt and len(prompt) < spec.min_prompt_len:
        need = f"at least {spec.min_prompt_len} characters" if spec.min_prompt_len > 1 else "a non-empty prompt"
        raise VidoGridError(f"{spec.id} needs {need}.")
    if spec.max_prompt_len is not None and len(prompt) > spec.max_prompt_len:
        raise VidoGridError(f"{spec.id} accepts prompts of at most {spec.max_prompt_len} characters, got {len(prompt)}.")

    options = dict(options or {})
    unknown = sorted(set(options) - set(spec.params))
    if unknown:
        allowed = sorted(spec.params) or "none"
        raise VidoGridError(f"Unknown option(s) {unknown} for {spec.id}. Allowed options: {allowed}.")

    fields: dict[str, Any] = {"prompt": prompt} if spec.takes_prompt else {}
    if spec.send_model:
        fields["model"] = spec.send_model
    for name, p in spec.params.items():
        if name in options and options[name] is not None:
            fields[name] = _coerce(name, p, options[name])
        elif p.always_send and p.default is not None:
            fields[name] = p.default

    if spec.frame_fields and fields.get(spec.frame_mode[0]) == spec.frame_mode[1]:
        urls = [v for v in (image_urls or []) if v]
        uuids = [v for v in (history_uuids or []) if v]
        if urls and uuids:
            raise VidoGridError(f"{spec.id}: give the frames either as image URLs or as history uuids, not both.")
        frames = urls or uuids
        if uuids and (not spec.history or spec.frame_urls_only):
            raise VidoGridError(f"{spec.id} frames must be image URLs.")
        if len(frames) > 2:
            raise VidoGridError(f"{spec.id} in {spec.frame_mode[1]} mode takes at most 2 images (start frame, last "
                                f"frame). For more images use {spec.frame_mode[0]}='"
                                f"{'omni' if spec.frame_mode[1] == 'frames' else 'ingredient'}'.")
        if video_urls or (audio_urls and not spec.frame_audio):
            raise VidoGridError(f"{spec.id} in {spec.frame_mode[1]} mode takes only start/last frame images"
                                f"{' and audios' if spec.frame_audio else ''}.")
        for name, url in zip(spec.frame_fields, frames):
            fields[name] = url
        auds = _check_refs("reference audios", spec.audio_urls, audio_urls, spec.id)
        if auds:
            fields[spec.audio_urls.field] = auds
        return spec.endpoint, fields
    imgs = _check_refs("reference images", spec.image_urls, image_urls, spec.id)
    hist = _check_refs("reference history uuids", spec.history, history_uuids, spec.id)
    vids = _check_refs("reference videos", spec.video_urls, video_urls, spec.id)
    auds = _check_refs("reference audios", spec.audio_urls, audio_urls, spec.id)
    # The backend counts a ref_history image toward the total (Vela video 12, Muse image 10).
    if spec.max_total_refs is not None and len(imgs) + len(hist) + len(vids) + len(auds) > spec.max_total_refs:
        raise VidoGridError(f"{spec.id} accepts at most {spec.max_total_refs} references in total.")
    if imgs and hist and (spec.exclusive_refs or (spec.image_urls and spec.history
                                                   and spec.image_urls.field == spec.history.field)):
        raise VidoGridError(f"{spec.id}: use either image URLs or history uuids, not both.")
    for refs, vals in ((spec.image_urls, imgs), (spec.history, hist), (spec.video_urls, vids),
                       (spec.audio_urls, auds)):
        if refs and vals:
            fields.setdefault(refs.field, []).extend(vals)
    if spec.check:
        spec.check(spec, fields, imgs, vids)
    return spec.endpoint, fields
