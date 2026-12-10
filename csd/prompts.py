"""Prompt templates for Qwen Image 2.1, written by the rules of its official prompt enhancer
(skill qwen-image-21-prompt, Part A):

* one continuous paragraph, an instruction that leads with the operation;
* identity comes from the reference picture, never described in words (words make the model redraw the face);
* every reference gets its role stated, with <image1>, <image2> ... when there is more than one picture,
  no tags when there is exactly one;
* requirements stated affirmatively (keep / only / the same), no prohibition lists;
* no resolution or aspect ratio in the text (the canvas size comes from the latent);
* rows and columns stated explicitly, each panel's place in words, profile direction named by side of the image.

The grid wording grew out of the user's own tested workflow qwen21_storyboard_2kupscale_character_data.json.
Labels and the character name are drawn by the node afterwards, so the model is never asked for text.
"""
from __future__ import annotations

import re

from . import spec as S

# What each view asks for. Head views and body views follow the user's storyboard workflow, rewritten affirmatively.
VIEW_TEXT = {
    "head_front": "a frontal head-and-shoulders portrait framed from the top of the hair to just below the collarbones, head and shoulders facing the camera, eyes looking straight ahead",
    "head_45_right": "a three-quarter head-and-shoulders portrait framed from the top of the hair to just below the collarbones, with the head and shoulders turned together about "
                     "forty-five degrees toward the right side of the image, the nose pointing to the right side of the "
                     "image and both eyes visible",
    "head_45_left": "a three-quarter head-and-shoulders portrait framed from the top of the hair to just below the collarbones, with the head and shoulders turned together about "
                    "forty-five degrees toward the left side of the image, the nose pointing to the left side of the "
                    "image and both eyes visible",
    "head_profile_left": "an exact ninety-degree profile head-and-shoulders portrait framed from the top of the hair to just below the collarbones, facing the left side of the image, "
                         "one eye visible and a clear side silhouette of forehead, nose, lips and chin, the shoulders "
                         "turned the same way",
    "headshot": "a frontal headshot from the top of the hair to the collarbones, face toward the camera",
    "bust": "a frontal bust portrait from the top of the hair to the waist, head and shoulders facing the camera, the "
            "figure filling the whole height of the frame with the clothing of the upper body clearly shown",
    "half_body": "a frontal half-body view from the top of the hair to the hips",
    "portrait": "a frontal portrait from the top of the hair to mid-thigh",
    "full_front": "a frontal full-body view, body and face toward the camera",
    "full_45_right": "a three-quarter full-body view with the whole body and head turned together about forty-five "
                     "degrees toward the right side of the image: the nose and toes point to the right side of the "
                     "image, the left shoulder is nearer the camera and the right shoulder is partly hidden behind "
                     "the torso, the figure clearly turned away from the camera rather than facing it",
    "full_profile_left": "an exact ninety-degree full-body profile facing the left side of the image, face, shoulders, "
                         "torso, hips and feet all turned the same way",
    "full_back": "a straight rear full-body view with the back toward the camera and the head facing away, showing the "
                 "back of the hairstyle, the back of the clothing and the backs of the shoes",
    # close-ups: the framing text of the 5tar5ystem MMH3 Character Sheet Builder (sheet_spec.VIEWS), word for word - each
    # says what is above / below the frame, so a back view cannot turn into a twisted front torso (butt, 2026-12-02)
    "face": "a tight close-up of the face, straight on, head level and centred, shoulders just in frame, eyes to camera, even frontal light - head and shoulders only, not a full body",
    "eyes": "an extreme close-up of the eyes only: both eyes, lashes, brows and the bridge of the nose inside the frame, iris colour and shape clear, looking straight into the lens. No mouth, no chin and no body in shot",
    "mouth": "a close-up of the mouth and chin only: lips, teeth if they show, and the chin inside the frame, head level and facing the camera. The eyes are out of shot",
    "hands": "a close-up of both hands raised beside the chest, palms toward the camera with the fingers spread: knuckles, nails, thumbs and the backs of the hands are all inside the frame. Only the hands and wrists are in shot - no face",
    "feet": "a close-up of both feet from the ankle down: the footwear if any, the toes and the ankles inside the frame, feet together on the ground and pointing toward the camera. No legs above the ankle, no face",
    "breasts": "framed on the chest: both breasts inside the frame, straight on and fully visible, nipples in shot, the collarbone above the frame. No face in shot",
    "groin": "framed on the groin and the top of the thighs: the genital area inside the frame, straight on with the legs slightly apart, the waist above the frame. No face in shot",
    "butt": "framed on the buttocks seen from directly behind at hip height: both cheeks inside the frame, the lower back above the frame and the thighs below it. No face in shot",
}

POSE_TEXT = {
    "Neutral": "standing upright in a relaxed neutral stance, arms resting naturally at the sides, feet comfortably apart",
    "A-pose": "standing in an A-pose, both arms straight and spread out to the sides at about forty-five degrees "
              "from the body, the hands held well away from the hips with clear backdrop visible between each arm "
              "and the torso",
    "T-pose": "standing in a T-pose, arms stretched straight out to the sides at shoulder height",
    "Sitting": "sitting upright on a plain stool, hands resting on the thighs",
    "Kneeling": "kneeling upright on both knees, hands resting on the thighs",
    "Walking": "mid-stride in a natural walk",
    "Contrapposto": "standing in contrapposto, weight on one leg with the hip shifted",
    "Hands on hips": "standing with both hands on the hips",
    "Arms crossed": "standing with the arms crossed over the chest",
    "Hand through hair": "standing with one hand running through the hair",
}

ROW_NAMES = {1: ["only row"], 2: ["top row", "bottom row"], 3: ["top row", "middle row", "bottom row"]}
COL_NAMES = {1: ["only column"], 2: ["left column", "right column"], 3: ["left column", "middle column", "right column"]}

NUM = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six"}


def _place(layout: S.Layout, cell: S.Cell) -> str:
    r0, c0, r1, c1 = cell.area
    if layout.rows == 1 and layout.cols == 1:
        return "the panel"
    col = COL_NAMES[layout.cols][c0] if c1 - c0 == 1 else "spanning several columns"
    if r1 - r0 == layout.rows and layout.rows > 1:
        return f"the {col}, filling its full height"
    if layout.rows == 1:
        return f"the {col}"
    return f"the {ROW_NAMES[layout.rows][r0]}, {col}"


def ordered_refs(spec: S.SheetSpec) -> list[dict]:
    """Pictures in the order they are wired (the user's numbering): face, outfit, prop, background, pose, other."""
    order = {r: i for i, r in enumerate(["face", "outfit", "prop", "background", "pose", "other"])}
    refs = [r for r in spec.refs if r["enabled"]]
    return sorted(refs, key=lambda r: order.get(r["role"], 9))[:S.MAX_REFERENCE_PICTURES]


SLOT_TEXT = {"outfit": "the complete outfit: every garment, accessory and shoe in it",
             "coat": "the coat or jacket", "top": "the top garment", "bottom": "the trousers or skirt", "dress": "the dress", "shoes": "the shoes",
             "hat": "the headwear", "accessory": "the accessory"}


def _clothing_refs(refs: list[dict]) -> list[tuple[int, dict]]:
    return [(i, r) for i, r in enumerate(refs, start=1) if r["role"] == "outfit"]


def _note(r: dict) -> str:
    return (r.get("note") or "").strip().rstrip(".")


def _ref_clauses(refs: list[dict]) -> tuple[str, str]:
    """(lead sentence, the plain sentence). With more than one picture this is the user's own way of writing it
    in their Qwen editor workflow: one plain sentence naming each picture by number - the character in image 1,
    face unchanged, wearing the clothes of image 2, holding the prop of image 3, in the setting of image 4, in the
    pose of image 5."""
    if len(refs) <= 1:
        return ("Use the image as the only reference for the character: keep the same facial identity, apparent age, "
                "skin tone, hairstyle and hair colour, body shape and figure, body and height proportions, clothing, "
                "accessories and shoes, and the same rendering medium "
                "as the image.", "")
    tag = {id(r): f"<image{i}>" for i, r in enumerate(refs, start=1)}
    face = [r for r in refs if r["role"] == "face"]
    bits = []
    if face:
        f = face[0]
        bits.append(f"Take the character in {tag[id(f)]}"
                    + ", keeping the face, facial features, skin tone, hairstyle and hair colour, the body shape and figure "
                      "(bust, waist and hips) and the body and height proportions unchanged"
                    + (f" ({_note(f)})" if _note(f) else ""))
    else:
        bits.append("Create the character")
    cl = [r for r in refs if r["role"] == "outfit"]
    if cl:
        # each clothing picture has a slot (Settings of the reference: full outfit / top / bottom / shoes / hat /
        # accessory). A full outfit replaces the clothes of <image1>; a single piece is put on and everything else
        # the character wears is kept. (Before 2026-12-04 a single piece was also written "in place of the clothes".)
        def _src(r):   # a bundled costume is displayed on a faceless mannequin: say so
            return f"the faceless mannequin in {tag[id(r)]}" if r.get("library") == "costume" else tag[id(r)]
        full = [r for r in cl if r.get("slot", "outfit") == "outfit"]
        part = [r for r in cl if r.get("slot", "outfit") != "outfit"]
        manq = any(r.get("library") == "costume" for r in cl)
        src = tag[id(face[0])] if face else "the other pictures"
        if full:
            def _one(r):
                if r.get("library") == "costume":
                    return (f"the complete outfit displayed on {_src(r)}" + (f" ({_note(r)})" if _note(r) else ""))
                return f"the clothes from {tag[id(r)]}" + (f" with {_note(r)}" if _note(r) else "")
            bits.append("dressed in " + " and ".join(_one(r) for r in full)
                        + (f", every garment of it put on in place of the clothes in {src}, none of the clothes of {src} kept"
                           if any(r.get("library") == "costume" for r in full)
                           else " in place of the clothes in " + src))
        if part:
            bits.append("wearing " + " and ".join(
                f"{SLOT_TEXT.get(r.get('slot'), 'the piece')} "
                + ("worn by " if r.get("library") == "costume" else "from ") + _src(r)
                + (f" ({_note(r)})" if _note(r) and r.get("library") != "costume" else "") for r in part)
                        + ("" if full else f", every other garment worn in {src} kept exactly as it is"))
        bits.append("(only the garments and shoes named are taken from the mannequin: the mannequin itself, its blank head, "
                    "its body and its stance are not)" if manq else
                    "(only the clothes are taken, not the body or figure of the person wearing them)")
    for r in refs:
        if r["role"] == "prop":
            bits.append(f"holding the prop from {tag[id(r)]}" + (f" ({_note(r)})" if _note(r) else ""))
        elif r["role"] == "background":
            bits.append(f"in the setting of {tag[id(r)]}")
        elif r["role"] == "pose":
            bits.append(f"with {tag[id(r)]} as a pose picture: a faceless mannequin showing the pose (only the position of "
                        "its head, torso, arms and legs is taken, never its blank head, its colour, its surface or its "
                        "body shape)" if r.get("library") == "pose" else
                        f"with {tag[id(r)]} as a pose picture (only the pose of its figure is taken)")
        elif r["role"] == "other":
            bits.append(f"with {_note(r) or 'the detail'} from {tag[id(r)]}")
    return "", ", ".join(bits).replace(", (only", " (only") + "."


def cell_pose_tag(spec: S.SheetSpec, cell: S.Cell, refs: list[dict]) -> str | None:
    """The picture whose pose this cell takes: the pose dropped on it (bundled library), else a pose picture
    connected from outside; None for a cell without a pose (and for any cell that is not a whole-body view)."""
    if cell.view not in S.POSE_VIEWS:
        return None
    pid = (spec.cells.get(cell.id) or {}).get("pose")
    for i, r in enumerate(refs, start=1):
        if r["role"] == "pose" and pid and r.get("lib_id") == pid:
            return f"<image{i}>"
    for i, r in enumerate(refs, start=1):
        if r["role"] == "pose" and not r.get("lib_id"):
            return f"<image{i}>"
    return None


def _wear_sentence(refs: list[dict], single: bool = False) -> str:
    """The clothing pictures, stated as worn in every panel with each named accessory (the first Hero + 4 test lost
    the dress in the headshot and the gloves in the side views)."""
    cl = _clothing_refs(refs)
    if not cl or len(refs) <= 1:
        return ""
    full = [(i, r) for i, r in cl if r.get("slot", "outfit") == "outfit"]
    part = [(i, r) for i, r in cl if r.get("slot", "outfit") != "outfit"]
    tags = " and ".join(f"<image{i}>" for i, _ in full)
    notes = [_note(r) for _, r in full if _note(r)]
    s = ("The character wears" if single else "In every panel, portraits and close views included, the character wears")
    what = []
    if full:
        what.append(f"the clothing from {tags} with all of its accessories" + (f" ({'; '.join(notes)})" if notes else ""))
    what += [f"{SLOT_TEXT.get(r.get('slot'), 'the piece')} from <image{i}>" for i, r in part]
    s += " " + " and ".join(what)
    s += (", each one drawn wherever the view shows that part of the body, on the same side as in the "
          "reference.")
    if full:   # the whole outfit, down to the bottom edge
        s += (f" Every garment visible in the picture, from the neckline down to the bottom edge, is part of the outfit "
              f"from {tags}.")
    return s


# ----------------------------------------------------------------------------- bundled (mannequin) libraries
# Written by the rules of the official Qwen Image 2.1 prompt enhancer (edit part): with several pictures, say which
# one is the CANVAS (its composition and framing survive) and what each other picture supplies; lead with the
# operation; identity by pointing at the picture; affirmative wording; one blanket "keep" clause. Without a canvas
# the model copied whichever picture it liked: the costume mannequin's stance and full-length framing, or <image1>
# (tests 2026-12-04: bust came out full-length, lying poses came out as a standing figure plus a second one).
LOWER_WORDS = ("tights", "stocking", "legs", "pumps", "boots", "sandals", "sneakers", "shoes", "loafers", "slides",
               "barefoot", "trousers", "jeans", "chinos", "shorts", "skirt", "briefs", "bottom", "garter", "socks")


def _upper_note(note: str) -> str:
    """The garments of a bundled costume's note that a head-to-waist portrait shows. Naming the tights and the shoes
    in a bust prompt made the model draw the whole figure to show them (tests 2026-12-04)."""
    keep = [x.strip() for x in note.split(",") if x.strip() and not any(w in x.lower() for w in LOWER_WORDS)]
    return ", ".join(keep)


def _clothing_source(refs: list[dict], tag: dict, face: dict, upper: bool = False) -> str:
    cl = [r for r in refs if r["role"] == "outfit"]
    if upper:   # a portrait: only what is worn above the waist, and no shoe or legwear pictures
        cl = [{**r, "note": _upper_note(_note(r))} if r.get("library") == "costume" else r
              for r in cl if r.get("slot", "outfit") in ("outfit", "top", "hat", "accessory")]
        tag = {**tag, **{id(c): tag[id(r)] for c in cl for r in refs if r.get("lib_id") and r.get("lib_id") == c.get("lib_id")
                         and r["role"] == "outfit"}}
    full = [r for r in cl if r.get("slot", "outfit") == "outfit"]
    part = [r for r in cl if r.get("slot", "outfit") != "outfit"]
    bits = []
    for r in full:
        if r.get("library") == "costume":
            bits.append((f"the upper garments of the outfit on the mannequin in {tag[id(r)]}" if upper else
                         f"the complete outfit displayed on the mannequin in {tag[id(r)]}") + (f" ({_note(r)})" if _note(r) else ""))
        else:
            bits.append(f"the clothes from {tag[id(r)]}" + (f" with {_note(r)}" if _note(r) else ""))
    for r in part:
        bits.append(f"{SLOT_TEXT.get(r.get('slot'), 'the piece')} from {tag.get(id(r), '')}")
    if not full:
        bits.insert(0, f"the clothing worn in {tag[id(face)]}")
    return " and ".join(bits)


def _canvas_swap_prompt(spec: S.SheetSpec, cell: S.Cell, refs: list[dict], bg: str) -> str | None:
    """A portrait cell dressed from a bundled costume: a clothing swap, canvas = the person picture (enhancer rule),
    so the full-length mannequin picture supplies garments only and cannot set the framing."""
    face = next((r for r in refs if r["role"] == "face"), None)
    cl = [r for r in refs if r["role"] == "outfit"]
    if face is None or cell.view not in ("bust", "portrait", "half_body") \
            or not any(r.get("library") == "costume" for r in cl) or any(r["role"] == "pose" for r in refs):
        return None
    tag = {id(r): f"<image{i}>" for i, r in enumerate(refs, start=1)}
    ft = tag[id(face)]
    full = any(r.get("slot", "outfit") == "outfit" for r in cl)
    return " ".join(x for x in [
        f"Use {ft} as the canvas and change the clothing of the person in it: " +
        (f"the person now wears {_clothing_source(refs, tag, face, True)}, in place of the clothes worn in {ft}."
         if full else f"the person now wears {_clothing_source(refs, tag, face, True)}."),
        f"The pictures of the mannequin supply the garments only; the person, the framing and the camera distance come "
        f"from {ft}.",
        f"Keep the person's face, hairstyle, hair colour, skin tone, body shape and expression as in {ft}" +
        (f" ({_note(face)})" if _note(face) else "") + ".",
        VIEW_TEXT[cell.view][0].upper() + VIEW_TEXT[cell.view][1:] + ", showing the upper part of the new outfit.",
        bg.replace("The picture has a", "The backdrop becomes a"),
        "One soft, even, diffused light and a level camera height."] if x)


def cell_pose_text(spec: S.SheetSpec, cell: S.Cell, refs: list[dict]) -> str | None:
    """'in the pose of the figure in <imageN>' plus the pose in words (the picture alone was ignored and every cell
    came out standing, 2026-12-03); the back view says the pose is seen from behind (the library picture is reused)."""
    tg = cell_pose_tag(spec, cell, refs)
    if not tg:
        return None
    n = int(tg[6:-1])
    words = (refs[n - 1].get("words") or "").strip().rstrip(".")
    who = "mannequin" if refs[n - 1].get("library") == "pose" else "figure"
    s = f"in the pose of the {who} in {tg}" + (f" ({words[0].lower() + words[1:]})" if words else "")
    if cell.view == "full_back":
        s += ", the same pose seen from directly behind"
    return s


def _posed(spec: S.SheetSpec, L: S.Layout, refs: list[dict]) -> bool:
    return any(cell_pose_tag(spec, c, refs) for c in L.cells)


def _prop_refs(refs: list[dict]) -> list[tuple[int, dict]]:
    return [(i, r) for i, r in enumerate(refs, start=1) if r["role"] == "prop"]


def _prop_sentence(refs: list[dict], single: bool = False) -> str:
    """The prop, stated for every full-body panel like the clothing: said once at the start, only the first panel
    held it and the stance line ("arms at the sides") put it down in the others (2026-12-03)."""
    pr = _prop_refs(refs)
    if not pr:
        return ""
    names = " and ".join(f"the prop from <image{i}>" + (f" ({_note(r)})" if _note(r) else "") for i, r in pr)
    if single:
        return f"The character holds {names} in one hand."
    return (f"In every full-body panel the character holds {names} in the same hand; it stays in that hand in every "
            "view, seen from the side in the side views and partly from behind in the rear view.")


def _with_prop(stance: str, refs: list[dict]) -> str:
    """A neutral stance with a prop: one hand holds it, the other arm rests at the side."""
    if not _prop_refs(refs):
        return stance
    return (stance.replace("with arms resting naturally at the sides", "with one hand holding the prop and the other arm "
                           "resting naturally at the side")
                  .replace("arms resting naturally at the sides", "one hand holding the prop, the other arm resting "
                           "naturally at the side"))


def _background(spec: S.SheetSpec, has_bg_ref: bool) -> str:
    if spec.background == "ref" and has_bg_ref:
        return "Behind the character in every panel use the setting from the background reference, the same view of it in each panel."
    b = S.BACKGROUNDS.get(spec.background if spec.background != "ref" else "light")
    return (f"Every panel has the same flat, seamless, evenly lit plain {b['label'].lower()} studio backdrop, with the "
            f"character as the only subject in it.")


def with_trigger(text: str, trigger: str) -> str:
    """The LoRA trigger words in front of the prompt, joined with "，" as the user's CR Text Concatenate does."""
    trigger = (trigger or "").strip()
    return f"{trigger}，{text}" if trigger else text


def grid_prompt(spec: S.SheetSpec, layout: S.Layout | None = None, refs: list[dict] | None = None) -> str:
    """Stage A prompt: the LoRA trigger words (when a Settings LoRA is on), the prompt, the Extra prompt box."""
    text = _grid_prompt(spec, layout, refs)
    extra = (spec.extra_prompt or "").strip()
    return with_trigger(f"{text} {extra}" if extra else text, getattr(spec, "active_trigger", ""))


# Every cell (2026-12-05, user): one short plain request goes to the official prompt enhancer together with the
# pictures; the enhancer writes the full prompt. The pictures of a cell, numbered in this order: 图1 = the character,
# 图2 = the pose mannequin (posed cells only), then the clothing pictures, then the prop / background / other pictures.
# Every picture goes to the enhancer and to the picture step.
SLOT_ZH = {"coat": "外套", "top": "上衣", "dress": "连衣裙", "bottom": "下装", "shoes": "鞋子", "hat": "帽子", "accessory": "配饰"}

# The view of a cell without a pose. {wear} = "穿图N衣服" (or empty without clothing pictures).
# full_45_right is the user's own sentence (2026-12-05 01:42); the other four were proposed and accepted (01:42).
VIEW_ZH = {
    "full_front": "图1中的人{wear}, 全身站立, 正面对着镜头, 脸和脚尖都朝镜头",
    "full_45_right": "图1中的人原有身材不变,{wear45} 四分之三侧面视角, 全身站立，整个人的头部朝向,脸朝向和视线通通50度,"
                     "视线望向画面外侧(斜前方)不要看镜头, 镜头里人物只能看到侧面",
    "full_profile_left": "图1中的人{wear}, 全身站立, 90度正侧面, 脸、肩、身体和脚尖都朝画面左侧, 只看得到一只眼睛",
    "full_back": "图1中的人{wear}, 全身站立, 背对镜头, 看不到脸, 看得到后脑勺的头发、衣服的背面和鞋跟",
    "bust": "图1中的人{wear}, 正面胸像, 从头顶到腰, 脸和肩膀朝镜头",
}


def cell_pictures(refs: list[dict], posed: str | None) -> list[dict]:
    """The pictures of one cell in their numbering order (see above). `posed` = the library pose id of the cell."""
    person = [r for r in refs if r["role"] == "face"][:1]
    pose = [r for r in refs if r["role"] == "pose" and posed and r.get("lib_id") == posed][:1]
    rest = [r for r in refs if r["role"] == "outfit"] + \
           [r for r in refs if r["role"] in ("prop", "background", "other") or (r["role"] == "face" and r not in person)]
    # a first cell with a pose (user 2026-12-06 04:33): 图1 = the mannequin (the canvas), 图2 = the character
    return (pose + person + rest) if pose else (person + rest)


def _wear(pics: list[dict]) -> str:
    """穿图3衣服 / 穿图3的上衣和图4的鞋子 - a whole outfit is 衣服, a single piece its own name."""
    parts, dress, skip = [], [], []
    for n, r in enumerate(pics, start=1):
        if r["role"] == "outfit":
            slot = S.norm_slot(r.get("slot", "outfit"))   # several pieces of one picture: 图3的上衣、下装
            parts.append(f"图{n}衣服" if slot == "outfit" else
                         f"图{n}的" + "、".join(SLOT_ZH.get(p, "衣服") for p in slot.split(",")))
            if "dress" in slot.split(","):
                dress.append(n)
            if slot != "outfit":
                # the pieces not ticked are named as left out (user 2026-12-05 03:30: what is not ticked must not
                # go in); a dress covers top and bottom, so those two are not named against it
                on = slot.split(",")
                off = [p for p in S.WARDROBE_SLOTS if p != "outfit" and p not in on
                       and not ("dress" in on and p in ("top", "bottom"))]
                if off:
                    skip.append(f", 不要图{n}里的" + "、".join(SLOT_ZH[p] for p in off))
    if not parts:
        return ""
    # a dress takes the place of picture 1's top and bottom, so "keep the other clothes" does not keep them
    # (user 2026-12-05 03:26: the blue top stayed under a dress)
    swap = "".join(f", 图{n}的连衣裙代替图1的上衣和下装" for n in dress)
    # "其他衣服保持图1原样" (added 01:50) was taken out again (user 2026-12-05 04:35)
    return "穿" + "和".join(parts) + swap + "".join(skip)


def _others(pics: list[dict]) -> str:
    """Prop / background / other pictures (not set by the user yet: short plain clauses)."""
    bits = []
    for n, r in enumerate(pics, start=1):
        note = (r.get("note") or "").strip()
        if r["role"] == "prop":
            # the prop picture stays named (图N); the user's own note says how it is placed, added word for word
            # (user 2026-12-05 22:00 / 22:51: "手里拿着" taken out, 图N kept); no note: still named, "图N" (22:59 A;
            # the panel also refuses to run without a note, 22:59 B)
            bits.append(f"图{n}：{note}" if note else f"图{n}")
            bits.append(PROP_HIDDEN_ZH.format(n=n))   # 0.16 (user 2026-12-09 21:44)
        elif r["role"] == "background":
            bits.append(f"背景用图{n}")
        elif r["role"] == "other":
            bits.append(f"加上图{n}的{note or '细节'}")
    return ("，" + "，".join(bits)) if bits else ""


def prop_clauses(pics: list[dict]) -> str:
    """0.16: the prop clauses alone (the user's note word for word + the hidden-prop rule), numbered by where each
    prop picture sits in this cell's pictures - for the changed cells the enhancer writes (user 2026-12-10 00:31).
    With a note, the user's way of holding it comes first and the pose gives way (user 2026-12-10 00:36-00:40: a
    prop is put in to be used; squatting with both hands on the floor becomes one hand on the floor, one holding it)."""
    bits = []
    for n, r in enumerate(pics, start=1):
        if r["role"] != "prop":
            continue
        note = (r.get("note") or "").strip()
        bits.append(f"图{n}：{note}" if note else f"图{n}")
        if note:
            bits.append(PROP_FIRST_ZH.format(n=n))
        bits.append(PROP_HIDDEN_ZH.format(n=n))
    return ("，" + "，".join(bits)) if bits else ""


# head turns changed from the first cell (user 2026-12-05 06:47): the whole sentence, no clothing or background
HEAD_TURN_ZH = {
    "bust": "图1中的人的正面胸像, 从头顶到腰, 脸和肩膀朝镜头",   # Hero + 4: the bust from the whole-body base
    # head-and-shoulders, as the head views are framed (user 07:46: not the head alone)
    "head_45_right": "图1中的人, 头肩像, 从头顶到锁骨下方, 头和肩膀一起转向画面右侧45度, 视线也朝画面右侧",
    "head_45_left": "图1中的人, 头肩像, 从头顶到锁骨下方, 头和肩膀一起转向画面左侧45度, 视线也朝画面左侧",
    "head_profile_left": "图1中的人, 头肩像, 从头顶到锁骨下方, 90度正侧面, 头和肩膀都朝画面左侧, 只看得到一只眼睛",
}

FRAME_VIEWS = ("full_front", "full_45_right", "full_profile_left", "full_back")

# turned cells changed from the base (whole body), the user's own sentences:
# 45 degrees - the user's sentence and mannequin of 2026-12-05 09:46 (picture 2 = pose library twisting_02),
# straight to the encoder, no enhancer (user 10:53 / 10:55: follow my writing and my mannequin)
# 0.16: {p} = the mannequin's number (图2, or 图3 when the face cut is 图2 - P.DERIVED_ORDER)
ANGLE45_ZH = ("图1中的人原有身材不变, 按图{p}的姿势, 四分之三侧面视角, 全身站立，整个人的头部朝向,脸朝向通通50度,"
              "鼻子的中轴线和双腿间中轴线相同, 望向画面外侧(斜前方)不要看镜头, 镜头里人物只能看到侧面")
ANGLE45_POSE = "twisting_02"
# pose and side cells changed from the first one: + the face picture cut to hair + face as picture {n} (the last), the
# user's sentence (2026-12-06 20:31 / 21:03-21:05), put after the cell's own sentence
FACE_CUT_ZH = ", 图{n}只提供长相：五官、脸型、发型、发色和肤色, 全身皮肤为真实皮肤质感，所有裸露皮肤的肤色与图{n}一致"
# profile and back - picture 2 = the angle mannequin, through the enhancer (tested 09:25, user chose this 10:10)
ANGLE_DIR_ZH = {"full_profile_left": "全身站立, 90度正侧面, 脸、肩、身体和脚尖都朝画面左侧, 只看得到一只眼睛",
                "full_back": "全身站立, 背对镜头, 看不到脸, 看得到后脑勺的头发、衣服的背面和鞋跟"}
ANGLE_MANNEQUIN = {"full_profile_left": "angle_090L.png", "full_back": "angle_180.png"}

# the bases of the close-up boards (user 2026-12-05 11:33-11:46), straight to the encoder, backdrop = a plain
# light-grey picture (never the user's background picture or colour). {wear}: 穿图N衣服 from the clothing pictures.
CLOSE_BASE_ZH = "图1中的人全身赤裸没有穿任何衣服, {wear}, 全身站立, 正面对着镜头, 双手举在胸前两侧, 手心朝镜头, 五指张开，背景用图{bg}"
CLOSE_BASE_BARE_ZH = "图1中的人, 全身站立, 正面对着镜头, 双手举在胸前两侧, 手心朝镜头, 五指张开, 光着脚，背景用图{bg}"
# the 5tar5ystem Character Sheet Builder's own sentences, word for word (h3_character_sheet/sheet_spec.py)
ORIG_BREASTS = ("Framed on the chest: both breasts inside the frame, straight on and fully visible, nipples in shot, "
                "the collarbone above the frame. No face in shot.")
ORIG_GROIN = ("Framed on the groin and the top of the thighs: the genital area inside the frame, straight on with the "
              "legs slightly apart, the waist above the frame. No face in shot.")
ORIG_BUTT = ("Framed on the buttocks seen from directly behind at hip height: both cheeks inside the frame, the lower "
             "back above the frame and the thighs below it. No face in shot.")
# the user's words (11:40) + the original sentences written in (12:04 / 12:12 / 12:09)
ADULT_BASE_ZH = "图1中的人全身赤裸不穿任何衣服自然站立面对镜头，" + ORIG_BREASTS + "，" + ORIG_GROIN + "，背景用图{bg}"
# the back view: plain words only, no mannequin, no enhancer (user 12:08 / 12:09)
ADULT_BACK_ZH = "图1中的人全身赤裸不穿任何衣服, 全身站立, 背对镜头, 看不到脸, 看得到后脑勺的头发，" + ORIG_BUTT
# the user's sentence (2026-12-05 23:47), after "图2的姿势" in pose cells only: ① the base cell, ② a changed cell (23:48)
POSE_HEAD_FEET_ZH = "头部和脚部的朝向和角度要完全和图2中人偶的头部和脚部朝向一致"
LIGHT_GREY = "#cfcfd3"   # the panel's "Light grey" backdrop


# A first cell with a pose (tested 2026-12-06 02:32-04:42, user 04:33 / 04:38): 图1 = the mannequin as the canvas;
# the character only gives the looks; the enhancer writes out head / chest-back / camera; then the background picture
# is shown from 图1's camera. The "写明……" sentences are mine, tested and accepted by the user (04:38).
FIRST_POSE_HEAD_BODY = ("头的转向、倾斜和视线方向照图1中人体模型的头部，写明脸和后脑勺各朝哪个方向（朝镜头、朝画面左侧或右侧、朝上、朝下）；"
                        "胸口和后背的朝向照图1中人体模型的身体，写明胸口朝上、朝下、朝镜头还是背对镜头。")
FIRST_POSE_KEEP = "保持图1中人体模型的姿势、身体朝向、头的位置和朝向、四肢摆放、{keep}完全不变，写明镜头从人物的哪一侧拍、镜头高低、俯视还是平视。"
FIRST_POSE_BG = "然后将人物融入图{b}的背景中，图{b}的场景按图1的镜头方向、高低和俯视角度重新呈现，人物和地面的空间关系照图1不变。"
# a cell changed from the first one with a pose: the user's way of saying it (2026-12-06 03:45 / 03:57 / 03:59)
# 0.16: {p} = the mannequin's number. Changed cells take their pictures as P.DERIVED_ORDER says: what every changed
# cell shares first (图1 the first cell, 图2 the face cut when the cell takes one), the cell's own mannequin last, so
# the enhancer reads the shared part once (user 2026-12-09 21:37-21:47). Only the numbers changed, not the words.
DERIVED_ORDER = ("base", "prop", "face_cut", "pose")   # prop: the user's prop picture(s), 2026-12-10 00:31
POSE_SWAP_ZH = "图1中的人照图{p}的姿势, 严格保持图{p}中人偶的姿势不变, 四肢和脸的朝向不变, 身体大小与背景要和谐自然"
POSE_PLAIN_ZH = "图1中的人照图{p}的姿势"
# the prop may be out of sight in a pose or angle (behind the body, hand not shown): then leave it out rather than
# force it into the picture (user 2026-12-09 21:44); added after the prop's own clause, {n} = the prop's number
PROP_HIDDEN_ZH = "如果图{n}的道具在这个姿势或角度里看不见，就忽略它，不要硬画出来"
# changed cells with a prop note: who wins when the pose and the note want the same hand (user 2026-12-10 00:40)
PROP_FIRST_ZH = "道具怎么拿以图{n}的说明为准，姿势里那只手如果在撑地或做别的，就改成拿道具，其他部位照姿势不变"


def first_pose_request(pics: list[dict]) -> str:
    """The sentence of a first cell with a pose (pictures from cell_pictures: 图1 mannequin, 图2 character, ...)."""
    f = next(n for n, r in enumerate(pics, start=1) if r["role"] == "face")
    outfits = [(n, r) for n, r in enumerate(pics, start=1) if r["role"] == "outfit"]
    text = f"在图1上，把图1中的人体模型换成图{f}中的人"
    if len(outfits) == 1 and S.norm_slot(outfits[0][1].get("slot", "outfit")) == "outfit":
        text += f"，穿上图{outfits[0][0]}中的整套服装和配饰"          # the tested words (one whole outfit)
    elif outfits:
        text += "，穿上" + _wear(pics).removeprefix("穿")            # the plugin's words (user 04:38)
    text += f"。图{f}只提供长相：五官、脸型、发型、发色和肤色；" + FIRST_POSE_HEAD_BODY
    if outfits:
        text += "服装的颜色、款式和面料以" + "、".join(f"图{n}" for n, _ in outfits) + "为准。"
    for n, r in enumerate(pics, start=1):
        note = (r.get("note") or "").strip()
        if r["role"] == "prop":
            text += f"图{n}：{note}。" if note else f"图{n}。"
            text += PROP_HIDDEN_ZH.format(n=n) + "。"   # 0.16 (user 2026-12-09 21:44)
        elif r["role"] == "other":
            text += f"加上图{n}的{note or '细节'}。"
    b = next((n for n, r in enumerate(pics, start=1) if r["role"] == "background"), None)
    text += FIRST_POSE_KEEP.format(keep="镜头角度和构图" if b else "镜头角度、构图和背景")
    if b:
        text += FIRST_POSE_BG.format(b=b)
    return text


def cell_request(view: str, pics: list[dict], pose_zh: str = "", words: str = "", extra: str = "",
                 frame: int = 0) -> str:
    """The plain request for one cell (goes to the enhancer). pose_zh: the pose in words (poses.json zh)."""
    if pics and pics[0]["role"] == "pose":   # a first cell with a pose (user 2026-12-06 04:33): its own sentence
        text = first_pose_request(pics)
        for n, r in enumerate(pics, start=1):
            note = (r.get("note") or "").strip()
            if note and r["role"] in ("face", "outfit"):
                text += f"，图{n}：{note}"
        if words:
            text += "，" + words
        if extra:
            text += "，" + extra
        return text
    wear = _wear(pics)
    if any(r["role"] == "pose" for r in pics):
        # the user's sentence (2026-12-05 00:39): 图1中的人用图2的姿势穿图3衣服
        # + the head / feet sentence, word for word (user 2026-12-05 23:47; ① ② only, 23:48)
        text = ("图1中的人用图2的姿势, " + POSE_HEAD_FEET_ZH + (", " + wear if wear else "")
                + (f", {pose_zh}" if pose_zh else ""))
    elif view in VIEW_ZH:
        # the 45-degree sentence says 穿图2中的衣服 (user's words); the others 穿图2衣服
        wear45 = (re.sub(r"(图\d+)衣服", r"\1中的衣服", wear) + ",") if wear else ""
        text = VIEW_ZH[view].format(wear=wear, wear45=wear45)
    else:   # views the user has not worded yet: the plain clothing clause plus the view in English (not tested)
        text = "图1中的人" + wear + ", " + VIEW_TEXT.get(view, view)
    # no "keep picture 1's proportions" clause: with it the enhancer kept picture 1's pose too and the pose was not
    # replaced (user 2026-12-05 04:32); the long neck is fixed by the 9:16 Turnaround cells instead
    if wear:   # the user's way (2026-12-05 07:03): so the clothes of picture 1 are not carried over
        # "图1中的人" said once (user 07:04): 图1中的人全身赤裸没有穿任何衣服, 穿图2衣服, ...
        text = "图1中的人全身赤裸没有穿任何衣服, " + text.removeprefix("图1中的人").lstrip(", ")
    text += _others(pics)
    # the notes written under the character and clothing pictures (user 2026-12-05 03:17): "，图1：移除下装"
    for n, r in enumerate(pics, start=1):
        note = (r.get("note") or "").strip()
        if note and r["role"] in ("face", "outfit"):
            text += f"，图{n}：{note}"
    if words:
        text += "，" + words
    if extra:
        text += "，" + extra
    if frame:   # the red-box picture (user 2026-12-05 05:25/05:26): same height in every standing whole-body cell
        text += (f"，把人画在图{frame}的红框里，头顶碰到红框上边，脚底碰到红框下边，"
                 f"画面上不要显示红框")
    return text


# ----------------------------------------------------------------------------- the user's tested 2x2 templates
# Verbatim from the user's working workflow qwen21_storyboard_2kupscale_character_data.json (nodes #470 head,
# #546 body), the 2x2 sheets they already get good results with. Only the parts the panel sets are swapped in:
# the reference sentence (when there is more than one picture), the canvas shape, the backdrop and the stance.
HEAD_VIEWS = ("head_front", "head_45_right", "head_45_left", "head_profile_left")
BODY_VIEWS = ("full_front", "full_45_right", "full_profile_left", "full_back")

USER_HEAD22 = """{OPEN} create one head-and-shoulders character reference sheet containing exactly four panels in a strict two-by-two grid.

{CANVAS} Use two equal-width columns and two equal-height rows, with perfectly aligned boundaries and narrow, uniform light gray gutters. Keep panel sizes fixed and adjust the character’s framing within each panel. No merged cells, unequal panels, inset images, or irregular collage layouts.

Every panel shows exactly one head-and-shoulders portrait of the same character. {PRESERVE} Retain the reference image’s visual style and material rendering. Use {BACKDROP}, soft even diffused lighting, and a level eye-height camera throughout. Keep a calm neutral expression in all four views.

Arrange the views in this exact order:

Top left: Frontal head-and-shoulders portrait. The head and shoulders face directly toward the camera, with the eyes looking straight ahead.

Top right: Left three-quarter head-and-shoulders portrait. Turn the head and shoulders together approximately forty-five degrees toward screen right. The nose points toward screen right, primarily exposing the character’s left side of the face, with both eyes visible.

Bottom left: Right three-quarter head-and-shoulders portrait. Turn the head and shoulders together approximately forty-five degrees toward screen left. The nose points toward screen left, primarily exposing the character’s right side of the face, with both eyes visible.

Bottom right: Exact ninety-degree profile head-and-shoulders portrait facing screen left. Show only one eye and a clear side silhouette of the forehead, nose, lips, and chin. The shoulders follow the same side-facing orientation.

Maintain identical portrait scale, headroom, and eye height across all four panels. Show the complete hairstyle, head, neck, and shoulders without clipping the top of the head. Keep each portrait centered within its own panel.

Preserve the correct physical placement of asymmetric facial features, hair details, and accessories as the character turns. Do not create opposite views by simply mirroring the image. Keep the same character identity across all four views.

Output exactly four equally sized {PANEL} panels in one regular two-by-two grid. No full-body views, extra people, repeated viewpoints, text, numbers, labels, logos, or watermarks."""

USER_BODY22 = """{OPEN} create one full-body character reference sheet containing exactly four panels in a strict two-by-two grid.

{CANVAS} Use two equal-width columns and two equal-height rows, with perfectly aligned boundaries and narrow, uniform light gray gutters. Keep panel sizes fixed and adjust the character’s framing within each panel. No merged cells, unequal panels, inset images, or irregular collage layouts.

Every panel shows exactly one full-body view of the same character. {PRESERVE} Retain the reference image’s visual style and material rendering. Use {BACKDROP}, soft even diffused lighting, and a level camera throughout.

{STANCE} Keep the same stance across all four panels, rotating the entire character to produce the different views. The head follows the body’s orientation. Keep a calm neutral expression wherever the face is visible.

Arrange the views in this exact order:

Top left: Frontal full-body view. The body and face point directly toward the camera.

Top right: Three-quarter full-body view. Turn the entire body and head together approximately forty-five degrees toward screen right, showing the front and the character’s left side.

Bottom left: Exact ninety-degree full-body profile facing screen left. The face, shoulders, torso, hips, and feet all follow the same side-facing orientation.

Bottom right: Straight rear full-body view. The character stands with the back directly toward the camera. The head faces away from the camera without turning or looking back. Clearly show the rear hairstyle, the back construction of the clothing, and the backs of the shoes.

Maintain identical character scale, head height, and foot baseline across all four panels. Show the entire figure from the top of the hair to the soles of the shoes, with consistent comfortable margins above the head and below the feet. Keep each character centered and entirely inside its own panel.

Preserve the correct physical placement of asymmetric clothing details and accessories as the character turns. Do not create different views by simply mirroring the image. For rear details absent from the reference, naturally extend the existing hairstyle and clothing construction without inventing new decorations or accessories.

Output exactly four equally sized {PANEL} panels in one regular two-by-two grid. No close-ups, cropped heads, cropped feet, extra people, repeated viewpoints, text, numbers, labels, logos, or watermarks."""

USER_STANCE = ("The character stands upright in a relaxed neutral stance, with arms resting naturally at the sides "
               "and feet comfortably spaced.")


def _user_template(spec: S.SheetSpec, L: S.Layout, refs: list[dict]) -> str | None:
    """The user's own 2x2 prompt when the pass is their 2x2 head or body sheet, else None."""
    views = tuple(c.view for c in L.cells)
    if (L.rows, L.cols) != (2, 2) or views not in (HEAD_VIEWS, BODY_VIEWS):
        return None
    head = views == HEAD_VIEWS
    w, h = S.grid_size(L)
    square = abs(w - h) <= 64
    canvas = ("The overall canvas is square. All four panels must be identical squares with exactly the same width "
              "and height." if square else
              "The overall canvas is a vertical rectangle. All four panels must be identical vertical rectangles with "
              "exactly the same width and height.")
    if len(refs) <= 1:
        opening = "Using the supplied image as the sole character reference,"
        preserve = ("Strictly preserve the reference character’s facial identity, apparent age, skin tone, eyes, "
                    "hairstyle, hair color, body shape and figure, body and height proportions, clothing, and accessories." if head else
                    "Strictly preserve the reference character’s facial identity, apparent age, skin tone, hairstyle, "
                    "hair color, body shape and figure, body and height proportions, clothing construction, colors, accessories, "
                    "and shoes.")
    else:
        lead, roles = _ref_clauses(refs)
        opening = f"{roles} Using these reference images,"   # the user's plain sentence, then their template
        preserve = ("Strictly preserve the character’s facial identity, apparent age, skin tone, eyes, hairstyle and "
                    "hair color, body shape and figure (bust, waist and hips), and body and height proportions from the face "
                    "reference." + (" " + _wear_sentence(refs) if _wear_sentence(refs) else ""))
    bg = S.BACKGROUNDS.get(spec.background if spec.background != "ref" else "light")
    if spec.background == "ref" and any(r["role"] == "background" for r in refs):
        backdrop = "the setting from the background reference behind the character, the same view of it in every panel"
    else:
        backdrop = f"a plain {bg['label'].lower()} studio background"
    tags = [cell_pose_tag(spec, c, refs) for c in L.cells]
    per_panel = len(set(tags)) > 1
    texts = [cell_pose_text(spec, c, refs) for c in L.cells]
    stance = (_with_prop(USER_STANCE, refs) if not any(tags) else
              f"The character is {texts[0]}." if not per_panel else
              "Each panel gives its own pose below.")
    t = USER_HEAD22 if head else USER_BODY22
    if not head and per_panel:   # different poses per panel: each panel's line says its own pose
        t = t.replace(" Keep the same stance across all four panels, rotating the entire character to produce the "
                      "different views.", " Rotate the character to produce the different views.")
        for pos, tg, tx in zip(("Top left:", "Top right:", "Bottom left:", "Bottom right:"), tags, texts):
            i = t.index(pos)
            j = t.index("\n\n", i)
            t = t[:j] + (f" The character is {tx}." if tg else
                         " The character stands upright in a relaxed neutral stance.") + t[j:]
    if not head and any(tags):   # a kneeling or sitting figure has no shared foot baseline: that line made them stand
        t = t.replace("Maintain identical character scale, head height, and foot baseline across all four panels. Show "
                      "the entire figure from the top of the hair to the soles of the shoes, with consistent comfortable "
                      "margins above the head and below the feet.",
                      "Maintain identical character scale across all four panels. Show the entire figure inside its "
                      "panel, with comfortable margins around it.")
        t = t.replace(" Rotate the character to produce the different views.", " Each panel shows its own pose from its own view.")
    if not head and _prop_sentence(refs):
        stance += " " + _prop_sentence(refs)
    return (t.replace("{OPEN}", opening).replace("{CANVAS}", canvas).replace("{PRESERVE}", preserve)
             .replace("{BACKDROP}", backdrop).replace("{STANCE}", stance)
             .replace("{PANEL}", "square" if square else "vertical rectangular"))


def _grid_prompt(spec: S.SheetSpec, layout: S.Layout | None = None, refs: list[dict] | None = None) -> str:
    """Stage A: the sheet (or one pass of it, `layout`) in one picture. `refs` overrides the pictures (only the
    pictures of this pass)."""
    L = layout or spec.layout_obj()
    refs = refs if refs is not None else ordered_refs(spec)
    own = _user_template(spec, L, refs)
    if own:
        return own
    lead, roles = _ref_clauses(refs)
    n = len(L.cells)
    if L.rows == 1 and L.cols == 1:
        layout_text = "Create one character portrait of a single person."
    else:
        shape = (f"{NUM.get(L.rows, L.rows)} row{'s' if L.rows > 1 else ''} and "
                 f"{NUM.get(L.cols, L.cols)} column{'s' if L.cols > 1 else ''}")
        uneven = any((c.area[2] - c.area[0]) > 1 or (c.area[3] - c.area[1]) > 1 for c in L.cells)
        layout_text = (f"Create one character reference sheet of a single person made of exactly {NUM.get(n, n)} panels "
                       f"arranged in {shape}" + (", with the panel sizes described below" if uneven else
                                                 ", all panels equal in size") +
                       ", separated by narrow, uniform light grey gutters with perfectly aligned edges.")
    panels = []
    for c in L.cells:
        v = VIEW_TEXT[c.view]
        pose = ""
        tx = cell_pose_text(spec, c, refs)
        if tx:
            pose = f", {tx}"
        elif c.view == "full_back":
            pose = ", in the same stance as the front view"
        elif S.VIEWS[c.view]["framing"] == "body":
            pose = f", {_with_prop(POSE_TEXT['Neutral'], refs)}"
        panels.append(f"In {_place(L, c)}: {v}{pose}.")
    body_cells = [c for c in L.cells if S.VIEWS[c.view]["framing"] == "body"]
    single = L.rows == 1 and L.cols == 1
    if single:
        bg = _background(spec, any(r["role"] == "background" for r in refs)).replace("Every panel has the same", "The picture has a") \
            .replace("in every panel", "").replace("in each panel", "")
        c0 = L.cells[0]
        if S.VIEWS[c0.view]["framing"] == "detail":   # a close-up: only that part of the body in the picture
            return " ".join(p for p in [lead, roles, "Create one close-up picture of the character.",
                                        VIEW_TEXT[c0.view][0].upper() + VIEW_TEXT[c0.view][1:] + ".",
                                        "The close-up fills the whole picture: only this part of the body is in view, "
                                        "sharp, centred and seen from a short distance, with the same skin tone and "
                                        "details as the character.",
                                        _wear_sentence(refs, True).replace(
                                            " Every garment visible in the picture, from the neckline down to the "
                                            "bottom edge, is part of the outfit", " Any garment visible is part of the outfit"),
                                        bg, "One soft, even, diffused light."] if p)
        own = _canvas_swap_prompt(spec, c0, refs, bg)
        if own:   # bundled mannequin pictures: the canvas form (see above)
            return own
        tx = cell_pose_text(spec, c0, refs) if S.VIEWS[c0.view]["framing"] == "body" else None
        pose = "" if tx else (f", {_with_prop(POSE_TEXT['Neutral'], refs)}" if S.VIEWS[c0.view]["framing"] == "body" else "")
        view = VIEW_TEXT[c0.view][0].upper() + VIEW_TEXT[c0.view][1:] + pose + "."
        if tx:   # the pose first, then the view (a side view written first came back standing, test 2026-12-03)
            n = int(cell_pose_tag(spec, c0, refs)[6:-1])
            view = (f"The character is {tx}" + ("" if refs[n - 1].get("standing") or "not standing" in tx else ", not standing upright")
                    + f". The picture shows this pose as {VIEW_TEXT[c0.view]}.")
        return " ".join(p for p in [lead, roles, layout_text, view,
                                    "The character is centred, with the whole framing inside the picture and the top "
                                    "of the head inside it, and keeps a calm neutral expression."
                                    + ((" The whole figure is inside the picture, with a clear strip of backdrop around it."
                                        if tx else
                                        " The whole figure from the top of the hair to the soles of the shoes is inside "
                                        "the picture, with a clear strip of backdrop below the feet and above the head.")
                                       if S.VIEWS[c0.view]["framing"] == "body" and c0.view not in ("half_body", "portrait")
                                       else ""),
                                    _wear_sentence(refs, True),
                                    _prop_sentence(refs, True) if S.VIEWS[c0.view]["framing"] == "body" else "", bg,
                                    "One soft, even, diffused light and a level camera height."] if p)
    consistency = ("Every panel shows the same character with the same face, hair, clothing and accessories; only the "
                   "view changes. Each panel holds exactly one view of the character, centred in its own panel, with "
                   "the framing named for that panel kept fully inside it and the top of the head inside the panel. "
                   "The character keeps a calm neutral expression wherever the face is visible.")
    if _posed(spec, L, refs):   # posed figures: no shared foot baseline (it made kneeling / sitting poses stand)
        consistency = consistency.replace("only the view changes.", "only the view and the pose change.")
        if len(body_cells) > 1:
            consistency += (" The full-body panels share one figure scale, and the whole figure is inside its panel "
                            "with a clear strip of backdrop around it.")
    elif len(body_cells) > 1:
        consistency += (" The full-body panels share one figure scale, one head height and one foot baseline, from the "
                        "top of the hair to the soles of the shoes, with a clear strip of backdrop below the feet and "
                        "above the head in every panel.")
    turns = ("Asymmetric details of the face, hair, clothing and accessories stay on their true side as the character "
             "turns; each side view is drawn as a real turn of the body, and views not visible in the reference extend "
             "the existing hairstyle and clothing naturally.")
    light = "One soft, even, diffused light and a level camera height are the same in every panel."
    return " ".join(p for p in [lead, roles, layout_text, " ".join(panels), consistency, _wear_sentence(refs),
                                _prop_sentence(refs) if body_cells else "", turns,
                                _background(spec, any(r["role"] == "background" for r in refs)), light] if p)


def hd_prompt(extra: str = "") -> str:
    """Stage C: one cell redrawn in HD - the user's own HD prompt, verbatim (storyboard workflow node #518). The cell
    is the only picture (an outfit photo as a second picture turned back views into front views, 2026-12-02).
    `extra` (an expression's words, the cell's own words) goes last."""
    base = ("Use the input image as the sole reference and create a higher-definition version with identical "
            "content. Preserve the original subject identities, faces, poses, clothing, object count, composition, "
            "viewpoint, colors, lighting, and all readable text and markings. Render the hair, skin, fabric, and other "
            "material details already present in the image clearly, with natural edges and realistic texture; correct "
            "blur and compression artifacts revealed by enlargement without adding or redesigning any visual content.")
    extra = (extra or "").strip()
    return base + (f" Only change the following: {extra}" if extra else "")
