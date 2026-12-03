"""Model registry: one entry per model, built from docs.vidogrid.ai (vidogrid-docs) and checked against the
vidogrid-backend User API routes (app/api/user_api/v1).

Adding a model means adding one entry here. Nothing else in the server changes.

Validation is deliberately permissive where the docs are ambiguous: the backend is the source of
truth, and a false local rejection is worse than a clear backend error.
"""
from __future__ import annotations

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
    endpoint: str  # path under /uapi/v1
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
# Legacy names (nano-banana-2 -> nano-banana-2.1, imagen-pro -> nano-banana-pro) are mapped by the backend but not
# offered here: list_models should show one id per model.
for _m, _s in (("nano-banana-pro", "Highest quality Nano Banana."),
               ("nano-banana-2.1", "Nano Banana 2.1, balanced quality and price."),
               ("nano-banana-2-lite", "Cheapest, fastest Nano Banana.")):
    _add(ModelSpec(
        id=_m, family="nano-banana", kind="image", endpoint="/generate_image", send_model=_m, summary=_s,
        params={
            "aspect_ratio": P("str", choices=("1:1", "16:9", "9:16", "4:3", "3:4"), default="1:1"),
            "resolution": P("str", choices=("1K", "2K", "4K"), default="1K"),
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
_add(ModelSpec(
    id="grok-image", family="grok", kind="image", endpoint="/imagen/grok", premium=True,
    summary="Grok image generation, up to 5 images per request.",
    params={
        "orientation": P("str", "landscape 16:9, portrait 9:16, square 1:1, vertical 2:3, horizontal 3:2.",
                         choices=("landscape", "portrait", "square", "vertical", "horizontal"), default="landscape"),
        "num_result": P("int", "Number of images.", min=1, max=5, default=1),
        "mode": P("str", "QUALITY applies to text-to-image only.", choices=("SPEED", "QUALITY"), default="SPEED"),
    },
    history=Refs("ref_history", 1),
    pricing="Flat price per image.",
    notes="Paid plans only. No reference image URLs: only a previous image generation uuid (reference_history_uuids).",
))
_add(ModelSpec(
    id="gpt-image-2.5", family="gpt-image", kind="image", endpoint="/imagen/gpt-image-2.5", premium=True,
    summary="GPT Image 2.5: flat-rate image generation and editing.",
    params={"aspect_ratio": P("str", choices=ASPECT_RATIOS_8, default="1:1")},
    history=Refs("ref_history", 1), pricing="Flat rate per image.",
    notes="Premium plan only. No mode/resolution/background options. No reference image URLs: only a previous "
          "image generation uuid.",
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
_VEO_NOTE = ("mode_image: frame = start/end frame images in order (1-2); ingredient = style/content images (1-3). "
             "Reference images: JPEG/PNG/WebP/HEIC/AVIF, 20MB each.")
_VEO_DUR = P("int", choices=(4, 6, 8))
for _m, _s, _dur, _modes, _vid, _price in (
    ("veo-3.1", "Veo 3.1, highest quality, with audio.", _VEO_DUR, ("frame", "ingredient"), False,
     "Flat price per video, by resolution."),
    ("veo-3.1-fast", "Veo 3.1 Fast, quicker turnaround.", _VEO_DUR, ("frame", "ingredient"), False,
     "Flat price per video, by resolution."),
    ("veo-3.1-lite", "Veo 3.1 Lite, the cheapest Veo.", _VEO_DUR, ("frame", "ingredient"), False,
     "Flat price per video, by resolution."),
    ("omni-1.1-flash", "Omni 1.1 Flash: up to 10s, or video editing with a reference video.",
     P("int", choices=(4, 6, 8, 10)), ("ingredient",), True, "Price by duration."),
    ("omni-1.2-flash", "Omni 1.2 Flash: 3-15s, start/end frames, references and video editing.",
     P("int", "Seconds; at most 10 when both a start and an end frame are given.", min=3, max=15),
     ("frame", "ingredient"), True, "Price by duration."),
):
    _add(ModelSpec(
        id=_m, family="veo", kind="video", endpoint="/video-gen/veo", send_model=_m, summary=_s,
        params={
            "resolution": P("str", choices=("720p", "1080p"), default="720p"),
            "duration": _dur,
            "aspect_ratio": P("str", choices=("16:9", "9:16"), default="16:9"),
            "mode_image": P("str", "How reference images are used.", choices=_modes, default=_modes[0]),
        },
        image_urls=Refs("ref_images", 3),
        video_urls=Refs("ref_videos") if _vid else None,
        pricing=_price,
        price_platform="web",
        notes=_VEO_NOTE + (" Reference videos (MP4/WebM/MOV, max 50MB and 30s) work in ingredient mode only."
                           if _vid else ""),
    ))
_add(ModelSpec(
    id="veo-extend", family="veo", kind="extend", endpoint="/video-extend/veo",
    summary="Continue a Veo or Omni video from its last frame. Model, aspect ratio and resolution are inherited.",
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
_add(ModelSpec(
    id="grok-imagine-video-1.5", family="grok", kind="video", endpoint="/video-gen/grok-imagine-video-1.5",
    premium=True, summary="Grok Imagine Video 1.5: 4-10s or 15s, up to 5 reference images.",
    params={"duration": P("int", choices=_GROK_15_DURATIONS, default=6), "resolution": _GROK_RES,
            "aspect_ratio": _GROK_ASPECT, "mode": _GROK_MODES, "skip_audio": P("bool", "True = silent video.")},
    image_urls=Refs("file_urls", 5), history=Refs("ref_images", 5), exclusive_refs=True,
    pricing="Flat price per clip, by resolution x duration.",
    notes="Paid plans only. With 2+ images, refer to them in the prompt as @image1, @image2... " + _GROK_REF_NOTE,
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
        pricing=f"Same as {_m}.", price_name=_m,
    ))

# ---------------------------------------------------------------- video: Seedance (/video-gen/seedance)
for _m, _s, _durs in (("sd-2", "Seedance 2: cost-effective, 5/10/15s.", (5, 10, 15)),
                      ("sd-2.5", "Seedance 2.5: cost-effective, up to 30s.", (5, 10, 30))):
    _add(ModelSpec(
        id=_m, family="seedance", kind="video", endpoint="/video-gen/seedance", send_model=_m, summary=_s,
        params={
            # The backend defaults are mode=fast and duration=4, both invalid for these models, so always send.
            "mode": P("str", "Required by the backend.", choices=("lower",), default="lower", always_send=True),
            "duration": P("int", choices=_durs, default=5, always_send=True),
            "aspect_ratio": P("str", choices=ASPECT_RATIOS_6, default="16:9"),
            "resolution": P("str", choices=("720p",), default="720p"),
        },
        image_urls=Refs("ref_images", 4),
        pricing="Flat price per clip, by duration.",
        price_platform="web",
        notes="Up to 4 reference images, 15MB each. No reference videos or audio. Cannot be extended.",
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
    if len(prompt) < spec.min_prompt_len:
        need = f"at least {spec.min_prompt_len} characters" if spec.min_prompt_len > 1 else "a non-empty prompt"
        raise VidoGridError(f"{spec.id} needs {need}.")

    options = dict(options or {})
    unknown = sorted(set(options) - set(spec.params))
    if unknown:
        allowed = sorted(spec.params) or "none"
        raise VidoGridError(f"Unknown option(s) {unknown} for {spec.id}. Allowed options: {allowed}.")

    fields: dict[str, Any] = {"prompt": prompt}
    if spec.send_model:
        fields["model"] = spec.send_model
    for name, p in spec.params.items():
        if name in options and options[name] is not None:
            fields[name] = _coerce(name, p, options[name])
        elif p.always_send and p.default is not None:
            fields[name] = p.default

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
    return spec.endpoint, fields
