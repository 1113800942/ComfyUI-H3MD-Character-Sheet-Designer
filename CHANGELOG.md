# Changelog

## 0.17 - 2026-12-10
- **Every model is a slot.** Base models, text encoder, VAE, LoRAs, the body swap LoRA, the prompt enhancer models,
  the face-cut model, SeedVR2 and the H3 video VAE: put any file in each slot - another name, a newer version (body
  swap 1.5, 3.0 ...), int8, GGUF, a merge, your own fine-tune. Nothing checks names, versions or hashes any more.
- **Setup page** checks the slots of the node it is opened from: a slot is fine when the file you picked exists. A
  missing item can be downloaded (recommended file) or filled with a file you already have, right there. LoRAs you
  switched off show as "off", not as missing. Fixes LoRAs placed by hand being shown as missing because their file
  name differed from the official one.
- Above each slot: the recommended file and where to get it - a hint, any file works.
- Slots a sheet cannot run without stop the run with a red message: base model, text encoder, VAE, enhancer model and
  its vision part, and the body swap LoRA when there are pose or side cells. The face-cut model is a hint only: when
  its slot is empty, pose and side cells are drawn without the cut face picture and the report says so.
- Each base model is required only at its own speeds: the 2 / 25-step base model only when 2 or 25 steps is picked
  (UC recommended, the official base model works too), the 8-step base model only at 8 steps.
- The text-only enhancer model (pe_t2i, 5.9 GB) is no longer listed as required - it has not been used since 0.16.

## 0.16 - 2026-12-10
- **Faster prompt enhancer, built in.** The sheet now runs the Qwen Image 2.1 prompt enhancer itself (same
  llama-cpp-python and the same official enhancer models): loaded once per sheet, each picture read once, and the
  cells changed from the first one written side by side. Hero + 4 with four poses at 1440p / 8 steps: 249 s -> 197 s
  on an RTX 5090 (enhancer about 114 s -> 62 s). The ComfyUI-Prompt-Enhancer node pack is no longer needed.
- Enhancer defaults: thinking on, no length limit (as in the official enhancer).
- Cells changed from the first one take their pictures in a fixed order - the first cell, the prop, the face cut,
  the pose mannequin last - so the shared pictures are read once. Cells that go straight to the encoder (45 degrees)
  keep their tested order.
- Props: every changed cell is given the prop picture and your prop note word for word (before, it only saw the
  small prop in the first cell and could mistake it for something else). Your note comes first: when the pose's hand
  is busy (on the floor), it changes to hold the prop and the rest keeps the pose. A prop that cannot be seen in a
  pose or angle is left out instead of forced in.
- The version number shows in one place only, the panel header; the node title is just the name (a workflow saved
  with an older "... v0.14" title gets the plain title back when it is opened).

## 0.15 - 2026-12-08
- New **Setup** page (🧰 in the top bar): every node pack and model the node uses, installed or missing, with a
  Download button for each model (Hugging Face, into the right folder, with progress and cancel), an Install button
  for node packs (through ComfyUI Manager; the Git address and command are shown when the Manager cannot install it)
  and an Open page link for Civitai files. A red number on the button counts missing required items.
- New **MODELS_AND_NODES.md**: official file name, download link, folder, size and use of every model, LoRA and node
  pack, written from the same list the Setup page uses.
- The detail pass and 4K use the official upscalers: ComfyUI-VOSR2 and ComfyUI's built-in SeedVR2 (0.28 or newer,
  models from Comfy-Org/SeedVR2).
- The 2-step LoRA is looked up by its official name, pytorch_lora_weights_v1_5.safetensors (the old longer name
  still works).
- The panel keeps a minimum width: a narrow node no longer lets the preview pictures cover the middle column.
- README: install section rewritten (minimum set / extras, tested platforms; macOS not tested).

## 0.14 - 2026-12-07
- The panel no longer checks models: the 2 / 8 / 25 speeds and Run can always be pressed (they were greyed out when
  users picked their own base models); a missing file is reported by the run itself, with the file the user picked.

## 0.13 - 2026-12-06
- Pose and side cells changed from the first cell: the face picture cut to hair + face is added as the last picture,
  with "图N只提供长相：五官、脸型、发型、发色和肤色, 全身皮肤为真实皮肤质感，所有裸露皮肤的肤色与图N一致".
  A pose dropped on any cell (the back view too) makes it a pose cell.
- The body swap and Anime_consistency LoRAs are rows of the LoRA list (on, 1.0, pose and side cells only).
  A missing body swap LoRA stops the run; a missing consistency LoRA is skipped and named in the report.
- The hair + face cut needs the SegFormer clothes model in models/segformer_b2_clothes (a missing model stops the run).
- The LoRA list's Defaults button is hidden. Example workflows are named by the version.

## 0.12 - 2026-12-06
- Pose cells: a first cell with a pose is drawn with the pose mannequin as the canvas (picture 1), the character
  giving only the looks, the head / chest-back / camera written out, and the background picture shown from the
  mannequin's camera. Cells changed from the first cell with a pose use a new plain sentence and load
  bfs_body_swap_v1.0 and Qwen2.1_Anime_consistency (1.0 each; skipped and named in the report when missing).
  The base model is loaded once for both chains.
- Props: a prop picture is always named in the prompt as "图N：{your note}" (the old "held in the hand" wording is
  gone); Run refuses a prop picture without a note.
- 8 steps: the uncensored LoRA is in the default LoRA list (8 steps only).

## 0.11 - 2026-12-05
- Pose library: the one unnumbered "preview" picture of each category now carries a number and sits at the end of
  its category (standing_15, sitting_15, …, side-sit_01); none was identical to another picture. Sheets saved with an
  old "<category>_preview" pose still load the same picture.

## 0.1.0 - 2026-12-05 - first release
- Eight layouts: Single portrait, Hero + 4, Head 2×2, Full body 2×2, Turnaround, Expressions 2×3, Closeups 2×2, Closeups 2×2 (Adult).
- One whole-body base drawn from your pictures; every other view (45°, profile, back, a picked pose) changed from it.
- Head 2×2 (front / 45° / profile / back, half body), Expressions 2×3, the Hero + 4 bust and the Single portrait cut
  from whole bodies, measured with DWPose; cuts smaller than their cell enlarged with VOSR2.
- Close-ups from a base of their own on a light-grey backdrop (eyes and mouth as strips).
- Pose library, wardrobe, angle mannequins built in; ComfyUI-PoseAtlas poses and outfits shown when it is installed.
- Expressions (LivePortrait face engine, 17 sliders), single-cell redraw (✎ / ↻), 4K button, H3 RefMod export.
- No picture inputs on the node (the panel is the way in).

## Development notes before 0.1.0
- Bundled pose and costume libraries (our own Qwen-generated pictures) ship in libraries/; the Poses page and Run no longer use ComfyUI-PoseAtlas or PoseAtlasLoader, and the Wardrobe tab lists the starter outfits. A published build does not depend on a third-party pose or clothing pack.
- Package skeleton: node shell with version in its title, panel shell (header with language and speed switches,
  icon rail, sheet preview, Sheet / Wardrobe / Props tabs, layout / pose / background / resolution cards, Run),
  model detection for the three speed tiers, English / Chinese language packs.
- Hero + 4: the hero is drawn on its own (3:4 bust portrait, half the sheet width), the four small views as a 2x2
  in a second pass; one picture per pass is saved as grid_N.png. (In one pass Qwen left the hero half empty.)
- Outfit pictures: worn in every panel, the face picture's clothing replaced; accessories named in the picture's
  note are written into the prompt.
  Outfit pictures carry a slot (full outfit / top / bottom / shoes / hat / accessory).
- One label size for the whole sheet.
- References: one picture per row with a large "What to take from this picture" box.
- Wardrobe: "Save to wardrobe" on outfit pictures; Wardrobe tab lists saved items (Use / Delete).
  Library in input/h3md_csd_wardrobe/.
- Seed: every Run draws a new seed; "Fixed seed" switch to keep one. Seeds of every cell saved in run.json.
- Redo: under Result, each cell has Redo (new seed for that cell's HD only, other cells reused; saved as a new run).
- Fix (found in the 15:39-15:52 tests): the HD redraw no longer gets the outfit picture; with it the model copied
  the outfit photo's front-facing angle and turned the back view into a front view (Redo could not fix it).
- Hero + 4: the four small views are now front / 45° right / profile left / back (the half-body cell came out as a
  second full-body front in every test). The second pass uses the hero picture in place of the face picture, so
  the face picture's own clothes cannot come back (2-step front view in the white top). Runs record their views;
  Redo refuses runs made with the older Hero + 4.
- Full-body panels keep a strip of backdrop below the feet (the crop trimmed the shoes off); the 45° view states
  which way the nose and toes point and which shoulder is hidden (it came out nearly frontal).
- A-pose: the arms are stated as spread away from the body with backdrop showing between arm and torso (2-step kept them at the sides).
- Sheet labels are short corner tags (Front, 45° right, Profile, Back, Portrait) in the top-left of each cell; the
  bottom band covered the shoes. The HD redraw keeps the figure's size and position (it enlarged it slightly).
- Expressions (step 5): the H3MD Expression face engine is bundled (csd/expr/, the user's own AGPL code + MIT
  LivePortrait / YuNet); drag an expression from the strip under the preview onto a face cell (or select the cell
  and click); strength, four fine-tune sliders and an extra-words box; the recipe's muscle line and the words go
  into that cell's HD prompt; "Save as new" keeps it (models/h3md_expressions/csd_styles/). Built-in styles and
  the user's photo / clip recipes are offered.
- Props tab (library like the wardrobe; input/h3md_csd_props/); prop pictures' notes say how the prop is used.
- Colour section (temperature, brightness, contrast, saturation, gamma; own code following the LayerStyle colour
  nodes); cells are saved ungraded so "Rebuild sheet · no GPU" can grade, rename and relabel a result again.
- 4K: every HD cell upscaled with the installed TE-Speed VOSR2 or SeedVR2 nodes (not bundled; greyed when missing).
- Export: "Also save as H3 RefMod" (MiniMaxH3RefModExtract, Full Reference, identity, 1024, separate stills,
  H3 video VAE) to models/refmods/character/<name>.
- Settings page (models in use, text encoder choice, optional parts) and Help page.
- All panel text localised (layouts, poses, backgrounds, views, speed tiers).
- With a face picture and an outfit picture, a dressed portrait is drawn first and used as the face reference for
  the grid (the first cell kept the face picture's clothes); "every garment from the neckline down is the outfit".
- Expressions 2x3: one headshot drawn once and shared by the six cells (a 2x3 grid came out misaligned).
- Closeups: each cell drawn on its own picture with close-up wording (still not working: open issue).
- Labels sized from the sheet's long edge. HD output turned into 3 channels (RefMod / upscalers).
- Profile views take expressions too (user report); where the face engine finds no face in a profile, the words in the HD prompt still apply.
- Expressions adjusted live (user request 18:00): the Layout view shows the last result's cells when it has the
  same layout; the cell editor shows a live preview (face engine only, no Qwen run; on the result cell's crop, or on
  the face picture before the first run) that follows the sliders while dragging; "Apply to this cell · about 5 s"
  redraws just that cell with the panel's expression (Redo now takes the panel's setting for that cell).
- Grid check: every multi-panel stage-A picture is checked for panels in the wrong place (brightness spread along
  each expected divider; good grids 0.7-2.3, misaligned ones about 25 in the tests) and drawn again with another
  seed when needed (up to twice; the redraws run only when the check asks for them).
- The fixed LoRAs (detailer 0.7 + low-resolution slider -2) apply only to the 2-step tier, as in the user's own
  workflows; with them the 8-step result was greyish and the 25-step one washed out.
- Settings: an editable LoRA list (file, strength, on/off, which speeds; add / remove; Defaults). It starts with
  the detailer + low-resolution slider ticked for 2 steps only.
- RunningHub: the LoRA list works there (method of H3MD Director 0.6.91): with no LoRA list from the server, a LoRA
  name and "Add LoRA" open RunningHub's own LoRA library (elsewhere the name is typed), and the server takes the
  names as given; the 2-step speed LoRA can be picked the same way (its name may differ there).
- Skeleton guide (Pose section, on by default): every stage-A picture gets a pose skeleton map laid out like its
  panels (OpenPose layout, drawn by this package from 3D poses turned per view: front, 45 degrees, profile, back;
  hidden face points left out) as its last reference; Qwen Image Edit reads keypoint maps natively.
