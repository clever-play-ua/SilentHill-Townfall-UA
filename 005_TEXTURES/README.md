# 005_TEXTURES — extracting game textures for repainting

## Current status (2026-12-01, session 2) — read this first

**Correction to session 1's biggest claim:** the "`PF_R8G8B8A8`, no compression"
conclusion below was **wrong**. That was `CTexture.PixelFormat` - the
format Decode() hands back AFTER decompressing - not what's actually on
disk. Checked properly this time (`tex.PlatformData.PixelFormat`, read
BEFORE calling Decode()) on three different textures from three different
categories: all three are **`PF_BC7`** on disk. The original "PF_BC7" string
spotted in session 1's hand-parsing attempt was right all along; what was
wrong was the byte-offset math built around it, not the format guess.
Don't trust `CTexture.PixelFormat` as "the on-disk format" again.

**Goal for this session, set by the user: maximum autonomy from .NET and
from any framework - a person with just Python should be able to do as
much of this as possible.** Status against that goal:
- **Finding assets, reading `AssetRegistry.bin`:** already pure Python
  (`tools/search_assets.py`), no change needed.
- **Decoding a texture to PNG:** proven possible in pure Python -
  `pip install texture2ddecoder` decodes the real on-disk BC7 bytes
  correctly in terms of *position* (text lands in exactly the right place,
  confirmed by eye), but the color channels come out scrambled and a quick
  BGRA-swap guess didn't fix it either - a real but small, isolated bug,
  not a structural one. Getting the exact byte range to feed the decoder
  (width/height/pixel-format/mip-payload-offset) still used CUE4Parse/.NET
  as a cross-check oracle this session, not yet reimplemented as a
  standalone Python parser - see "Decoding without .NET" below for the
  exact offset rule that was confirmed to work.
- **Encoding a repainted PNG back to BC7:** solved, pure Python -
  `pip install texfury`, see "Encoding without .NET" below. Output byte
  count matches the original exactly for same-dimension images.
- **Repacking into something the game loads:** the override MECHANISM is
  now empirically proven to work (not just read about) - see "Repacking
  into the game" below. A full real edit (texfury-encoded BC7 spliced into
  the extracted Legacy asset) currently fails with a specific, understood-
  in-outline parser exception - see "The open bug" below. This is the
  single concrete thing left before the whole pipeline is end-to-end and
  .NET-free.

## Current status (2026-11-30, session 1) — kept for history, see correction above

**Solved:** pulling a real, correctly-decoded texture PNG straight out of the
live game, via actual CUE4Parse (the same library FModel is built on), no
GUI needed. See "The working pipeline" below. Also solved: a fast, repeatable
way to find any asset's real `/Game/...` path from just a screenshot - see
"Finding an asset from a screenshot" below, now scripted
(`tools/search_assets.py`) instead of re-typed every time.

**Not all textures are the same shape - check which kind before promising a
clean repaint.** This session found and confirmed FOUR distinct texture
"shapes" in this game, only some of which are directly paintable as a single
flat PNG. See "Asset catalogue" below for the full list with exact paths.
Quick summary:
1. **Photogrammetry scans** (`ProtestScans`) - scattered UV-atlas triangles,
   NOT directly paintable. Unsolved - see "The reflatten problem".
2. **Simple decal text** (`StreetFurniture/ProtestPlacards`) - plain flat
   PNG, directly paintable, no mesh involved in the image itself.
3. **2D paper items** (`AlwaysCook/Items/2D_Examine_Images/`) - plain flat
   PNG (art + paper texture baked together), directly paintable. This is
   the single richest category - ~100+ readable notes/documents in the game.
4. **Hard-surface hero props** (`HeroProps/<PropName>/`) - box/prop UV
   unwrap, readable in large rectangular chunks (not scrambled like #1) but
   still a multi-panel sheet, not one picture. Paintable with care about
   panel boundaries.

**Still not solved: writing an edited PNG back into the game.** Nobody has
attempted the reverse direction yet - see "Repacking back into the game
(not built yet)" near the end. Don't promise a finished round-trip to the
user until that section stops saying "not built."

## Why this folder exists

The user wanted to find and repaint the protest-sign placard textures seen
in a Townfall trailer screenshot (signs like "A CRIME ON OUR COMMUNITY",
"THIS TOWN IS OURS", "WE NEED JUSTICE", a crossed-out "C.E.G."), the same way
they repaint painting textures in their other project (RE9). This folder is
the start of a general "extract a game texture, let a human repaint it,
convert the repaint back in" pipeline - `000_WORK/texture_extracted/PLACARDS/` is as far
as it got this session (raw atlas PNGs, not yet flattened/paintable).

## Finding an asset from a screenshot

The whole workflow this session, repeated for every one of the four
catalogue entries below: user pastes a screenshot of something in-game ->
pick 1-2 distinctive words or names visible in it (a sign's text, a
character's name, a label) -> search for them -> read the surrounding path
to find the real asset name -> try it in `TexExporter`. Usually 1-3 minutes
per asset once you know the trick, because the asset's own internal name
almost always echoes something visible on screen (e.g. a note titled
"Shorefront Family Clinic...suspending services" lives at
`T_UI_Note_On_Clinic_Door` - "Clinic" + "Door" from the visible scene, not
the letterhead text).

```
cd 005_TEXTURES/tools
python search_assets.py "SomeDistinctiveWord"
python search_assets.py --names-only "SomeDistinctiveWord"   # shorter, names only
```

Then feed the real path(s) you find to `TexExporter` (see "The working
pipeline" below) to confirm - a wrong guess just 404s instantly, so it's
cheap to try a few candidates.

**Naming convention worth knowing**, seen across every category below: the
*item/Blueprint* you'd think of first (e.g. `2D_Item_Paper_Organ_Transplant_Card`,
a gameplay object) is usually a DIFFERENT asset from the actual *texture*
(e.g. `T_UI_Organ_Transplant_Card` or `T_Paper_Organ_Transplant_Card`) that
Blueprint references internally. `AssetRegistry.bin` lists both, but only
the texture one is loadable as a `UTexture2D`. If a path 404s in
`TexExporter`, try swapping the `2D_Item_Paper_`/`2D_Item_Examine_` prefix
for `T_UI_Paper_`, `T_UI_Item_Ex_` (examine-art variant, see category 3), or
`T_2D_`/`T_Paper_` - one of those is almost always the real texture name,
usually sitting right next to the Blueprint in the same search hit.

## Asset catalogue — the four texture shapes found so far

### 1. Photogrammetry scans — `Environment/Props/Misc/ProtestScans/`

Real-world crumpled cardboard, laser/photo-scanned. UV atlas is scattered
rotated triangle islands with grey bleed padding - NOT directly paintable,
see "The reflatten problem". `SM_Placard_<Name>` (mesh) / `MI_Placard_<Name>`
(material) / `T_Placard_<Name>_D` (diffuse texture) per sign:
`ACrimeOnOurCommunity`, `BringDownCEG`, `CPoundG`, `LetTheFerriesIn` (+
`_RED` variant), `NoCEG_Fossil`, `NoCEG_RedX`, `SaveOurTown`,
`ThisTownIsOurs`, `WeNeedJustice`. Plus `MI_ProtestBanner_02`,
`MI_ProtestBanners_01` (+ `_01WPO`), `MI_ProtestCardboard`,
`MI_Sheet_BringDownCEG`, base cloth scans `dkg_Cloth_Banner_01a/01b`, and a
`VertexAnimated/` subfolder with an animated version of one sign. Full list
of all 52 related assets: `005_TEXTURES/placard_textures.txt` covers the 10
textures; `python tools/search_assets.py --names-only ProtestScans` for the
rest.

### 2. Simple decal text — `Props/Exterior/StreetFurniture/ProtestPlacards/`

A second, much simpler protest-sign variant: plain black text on a
transparent/white background, no mesh distortion at all (`T_ProtestPlacard_
NoCEG`, `_JusticeForSouthWell`, `_MoneyWontBringBackMySon`) - composited
onto a generic wood-board material (`MI_ProtestPlacard_Wood`/`_A`/`_C`) by
the material graph, so the text layer is stored completely flat. **Directly
paintable, confirmed by eye.** Likely the background/distant-LOD version of
the same signs as category 1. Also has decal variants
(`MI_Decal_Protest_Justice`/`_Money`/`_NoCEG`/`_WeNeedTheTruth`).

### 3. 2D paper items — `AlwaysCook/Items/2D_Examine_Images/`

**The big one** - a whole folder of readable in-game documents/notes/posters,
~100+ entries, every single one a plain flat PNG (paper texture + printed
text baked together in one image, confirmed by eye on several). Two naming
sub-patterns:
- Ordinary item texture: Blueprint `2D_Item_Paper_<Name>_C` pairs with
  texture `T_UI_Paper_<Name>` (most common) or `T_2D_<Name>` (a handful,
  e.g. the `Poster` items). Example confirmed this session:
  `T_UI_Note_On_Clinic_Door` (the "Shorefront Family Clinic...suspending
  services" notice).
- **Examine-art variant**, in the `ConsumeExamines/Final_Examine_Art/`
  subfolder: `T_UI_Item_Ex_<Name>` - a pre-rendered CLOSE-UP shot of the
  item being held/examined (already has the grime/blood overlay, alpha
  background, exact framing the player sees). Example confirmed this
  session: `T_UI_Item_Ex_ZoesLanyard` (Zoe's "Access ID" badge) - this is
  the EASIEST category of all, since it's already the final composited
  shot, not a raw material texture.

A non-exhaustive sample of names seen while searching (there are many more -
`python tools/search_assets.py --names-only "2D_Item_Paper_"` for the full
list): `Atlas_Square_Apartment_Note`, `BoatTour_Cancelled_Notice`,
`Boil_Water_Notice`, `CEGTower_MeetingMinutes`, `CEGTower_NoteFromDeadRichard`,
`CEG_Memo`, `Clara_Woods_House_3_Today/Tomorrow/Yesterday`,
`Construction_Halted_Notice`, `Feeling_Sick_Note`, `Gaming_Magazine`,
`Gardeners_Obituary`, `Haldane_Hotel`, `Hand_Delivered_Letter`,
`Harbour_Notice`, `HotelRoomNote`, `Jess_Legal_Advice`, `JoePhoto`,
`Lamenting_Poem`, `Medical_Security_Note`, `Newspaper_Service_ShutDown`,
`Note_On_Jess_Door`, `Note_On_Patient_Records`, `Ordell_File`,
`Organ_Transplant_Card` (texture: `T_UI_Organ_Transplant_Card` /
`T_Paper_Organ_Transplant_Card`, also exists as a `HeroProps/ItemsOfInterest`
3D prop version), `Otherworld_Patient_List`, `Patient_List`,
`Protest_Flyer` (texture: `T_UI_Paper_Protest_Flyer`), `Richard_Cover_Letter`,
`Store_Staff_Notice`, `Tenement_Handwritten_Note`, `Tenement_PC_File`.

### 4. Hard-surface hero props — `Environment/Props/HeroProps/<PropName>/`

Regular modeled (not scanned) 3D props - box/prop UV unwraps come out as
large, readable, mostly-axis-aligned rectangular panels (NOT scrambled
triangles like category 1), because a box unwrap is just "6-ish flat faces
laid out in a grid," not a crumpled-surface parametrization. Still a
multi-panel sheet though, not one single picture - repaint with awareness of
panel boundaries. Confirmed example: `TransplantBox/` (the "HUMAN ORGAN IN
TRANSIT" cooler box with combination locks) -
`SM_TransplantBox_Bottom`/`_Box`/`_ButtonA`/`_DialA`/`_Lid` (meshes),
`MI_TransplantBox_A` (+ `_Highlighted`) / `_B` (materials),
`T_TransplantBox_A_D`/`_MRO`/`_N` and `T_TransplantBox_B_D`/`_MRO`/`_N`
(4096x4096 textures - confirmed readable by eye: the UN3373 biohazard
diamond, "THIS WAY UP", dial numbers are all there, clearly laid out, just
not literally one rectangle). Also found but not investigated:
`HeroProps/ID_Cards/` - per-character ID badges as 3D props
(`T_ID_Card_JoeMcKenzie_D` confirmed to exist; Zoe's own badge apparently
only exists as the category-3 examine-art version, not a separate
`ID_Cards` entry - didn't find `T_ID_Card_Zoe*` anywhere in the registry).

## Where the real asset paths live

The game's `AssetRegistry.bin` (cooked asset path index - every asset in the
game, by path) is sitting as a LOOSE file inside the classic (non-IoStore)
part of `pakchunk0-Windows.pak`, unencrypted - **already extracted and
committed at `005_TEXTURES/AssetRegistry.bin`** (33MB) so nobody has to
redo this step. To refresh it after a game update:

```
001_TOOLS/repak/repak.exe get "F:\Games\Townfall_GOG\Townfall\Content\Paks\pakchunk0-Windows.pak" "Townfall/AssetRegistry.bin" > 005_TEXTURES/AssetRegistry.bin
```

`retoc.exe asset-registry AssetRegistry.bin` (the "proper" structured parser)
fails on this file with `Invalid Store end magic` - a real version-mismatch
limitation in retoc's parser for whatever serialization variant UE5.6 uses
here, not a retoc bug worth chasing. **Working fallback: the file is still
full of plain, readable path strings even unparsed** - a byte-offset regex
search with context (exactly what `tools/search_assets.py` does) is enough
to find real paths. Do NOT naively "extract all printable runs" instead -
adjacent packed strings run together with no separator and merge into
nonsense multi-megabyte blobs; searching FOR a specific keyword with a
bounded context window is the part that actually works.

The full 52-asset `ProtestScans` set was also pulled out as real (not
placeholder) Legacy `.uasset`/`.uexp`/`.ubulk` files via
`retoc.exe to-legacy -f ProtestScans --version UE5_6 <PaksDir> <outDir>` -
**point it at the whole `Paks` directory, not a single `.utoc`**, or it fails
with `container does not contain FIoChunkId ... ScriptObjects` (it needs
`global.utoc`/`global.ucas` alongside the chunk you actually want, for
cross-container script-object resolution). This got real files on disk but
turned out to be a dead end for actually reading the pixels - see next
section.

## The dead end: hand-parsing Legacy Texture2D bytes

First instinct was to hand-parse the Legacy `.uexp`/`.ubulk` pair (exactly
the files `retoc to-legacy` produces) as a BC7-compressed texture, because
the string `PF_BC7\0` is visibly present in the `.uexp` bytes near a
plausible `SizeX=2048, SizeY=2048` pair. **This was a wrong read of an
unrelated field** - the real, final `PixelFormat` is `PF_R8G8B8A8`
(uncompressed), confirmed once CUE4Parse decoded it correctly. Multiple
careful attempts to locate the real mip0 byte offset in `.ubulk` (using the
exact CUE4Parse C# source for `FTexturePlatformData`/`FTexture2DMipMap`/
`FByteBulkData` serialization, fetched from
`github.com/FabianFG/CUE4Parse` via a web-fetch agent, and the real
`EBulkDataFlags` enum values) all decoded to pure RGBA noise when BC7-decoded
- confirmed visually (saved PNG, read it back with the image tool) before
accepting failure, not just assumed. **Lesson for next time: don't hand-roll
a UE asset format parser from the spec when CUE4Parse itself is a NuGet
package you can just call** - see below.

## The working pipeline: real CUE4Parse via .NET, not FModel's GUI

FModel and UAssetGUI are both **GUI-only** - confirmed by running
`FModel.exe` directly (it opened a window, logged nothing export-related,
and exited) and by scanning `UAssetGUI.exe` for any CLI arg-parsing strings
(found none; it's a WinForms app that just launches, user saw this happen
with `--help` passed as a literal file path argument). Neither has a batch
CLI mode.

**What does work: write a tiny .NET console app against the real CUE4Parse
NuGet packages** (`CUE4Parse` + `CUE4Parse-Conversion`, same library
FModel itself is built on - not a reimplementation, not a guess). This repo
now has one: `005_TEXTURES/tools/TexExporter/`.

Setup (one-time):
- Needs the **.NET 10 SDK**, not just the runtime (FModel's own runtime is
  10.0.3, but `dotnet --list-sdks` showed only 8.0.203 - CUE4Parse 1.2.2 only
  targets net10.0). Installed via
  `winget install Microsoft.DotNet.SDK.10` (side-by-side with the existing
  8.x SDK, does not remove it).
- First `dotnet build`/`dotnet run` restores `CUE4Parse`/`CUE4Parse-Conversion`
  1.2.2.202611 from nuget.org (needs internet once; cached after under
  `%USERPROFILE%\.nuget\packages`).
- Needs a `.usmap` type-mappings file for this game (UE5 "unversioned
  properties" can't be deserialized without one) - **already sitting in the
  repo**: `001_TOOLS/FModel/Townfall.usmap`. Without it, every
  `LoadPackageObject` throws `MappingException: Package has unversioned
  properties but mapping file is missing`.
- Point `DefaultFileProvider` straight at
  `F:\Games\Townfall_GOG\Townfall\Content\Paks` (the whole folder - it reads
  the IoStore `.utoc`/`.ucas` containers directly, no need for `retoc`
  conversion at all for this path).

Usage:
```
cd 005_TEXTURES/tools/TexExporter
dotnet run -- textures ../../placard_textures.txt ../../../000_WORK/texture_extracted/PLACARDS
dotnet run -- mesh "Townfall/Content/.../SM_Placard_WeNeedJustice" <outDir>
```
`textures` mode: one in-game object path per line in, one real decoded PNG
out per line (`ctex.Width`/`Height`/`PixelFormat` printed for each - this is
where `PF_R8G8B8A8` was actually confirmed, not guessed).
`mesh` mode: exports the mesh + its materials + ALL their textures as a
`.glb` (glTF binary) via `ExportSession`/`ExportOptions(EMeshFormat.Gltf2,
...)` - this is what revealed `SM_Placard_WeNeedJustice` pulls in BOTH
`MI_Placard_WeNeedJustice` (the 2048x2048 `T_Placard_WeNeedJustice_D`, the
actual sign face) AND a second sub-mesh using `MI_ProtestCardboard` (a
shared 512x512 plain-cardboard material, presumably the back/edges) - two
separate mesh parts, two separate materials, confirmed via `trimesh`
inspecting the `.glb` (`geom.visual.material.name`, `geom.visual.uv` range
per part).

Key API shape (useful if the NuGet version bumps and method names move -
all of this was found by `Assembly.LoadFrom` + reflection dumps against the
actual installed package, not docs, since CUE4Parse's C# API isn't
documented anywhere public in a trustworthy way):
- `tex.Decode()` → `CUE4Parse_Conversion.Textures.CTexture` (`Width`,
  `Height`, `Data` raw RGBA bytes, `PixelFormat`).
- `TextureEncoder.Encode(ctex, ETextureFormat.Png, false, out string ext,
  100, 9, false)` → `byte[]` ready to `File.WriteAllBytes`.
- Full mesh+material+texture export needs an `ExportSession` (`.Add(obj)`,
  then `await session.RunAsync(outDir, exportOptions, progress, ct)`) -
  a bare `new StaticMeshExporter(mesh).ExportAsync()` throws `"Exporter must
  be added to an ExportSession before use"`.

## The reflatten problem (where next session should pick up)

`SM_Placard_WeNeedJustice`'s bounding box is `0.606m × 0.035m × 0.938m` -
basically a thin board, NOT a deep fold. But it's a real photogrammetry scan
of a crumpled real-world sign, so the surface has enough LOCAL bend that
flattening it wrong produces visible garbage, not just a slightly-off image:

1. **Naive projection** (just use each vertex's world X/Z, drop the thin Y
   "thickness" axis) - `005_TEXTURES/experiments/flatten_mesh_naive_projection.py`.
   Produces a blocky mess: several real, correctly-textured chunks (cardboard
   + readable letters) but with visible gaps/overlaps, because the local
   crumple means two points close in X/Z aren't necessarily close on the
   real surface.
2. **Hand-rolled BFS edge-unfold** (walk the face-adjacency graph from one
   seed triangle, place each new triangle's third vertex using its real 3D
   edge lengths to the two already-placed shared vertices, like unfolding a
   paper model) - `005_TEXTURES/experiments/unfold_mesh_bfs.py`. First pass
   gave **87 disconnected components** for one sign - turned out to be
   because glTF export duplicates vertices at every UV seam / hard-normal
   boundary, so two triangles that are geometrically touching often do NOT
   share a vertex INDEX. Fixed by re-deriving adjacency from rounded vertex
   POSITIONS instead of indices (down to 5 components, all 612 faces
   placed) - better, but the result still has visible diagonal drift and
   stray grey-padding patches landing on real geometry: small per-step
   errors in the two-candidate mirror-choice heuristic compound over ~600
   sequential placements with no global correction. Visually confirmed bad
   (read the PNG back, saw drift/overlap) before moving on - not assumed.
3. **Backface-culled naive projection** (hypothesis: the grey garbage patches
   were a front/back double-exposure, since `SM_Placard_WeNeedJustice` is one
   mesh NODE covering both the front text face AND ~113 other faces -
   edges/back - sharing the same material; maybe rasterizing all of them
   onto the same flat X/Z canvas was superimposing back-face content on top
   of the front). Checked properly before coding around it: 499/612 faces
   have `face_normal.y > 0.5` (front-facing), their own vertices alone still
   span `0.0059m to 0.0386m` in the "thickness" axis - **3.27cm of real
   relief across JUST the front-facing surface**. Confirmed the hypothesis
   wrong empirically, not just in theory: re-ran attempt 1's naive projection
   restricted to only those front-facing faces
   (`005_TEXTURES/experiments/flatten_frontface_only.py`) - result was
   visually indistinguishable from the unfiltered version, same grey patches
   in the same places. So it's not a backface double-exposure - the front
   surface itself is genuinely bumpy enough that flat X/Z projection
   distorts it. Rules out the "simple fix," confirms a real unwrap is needed.
4. **Not yet tried: `xatlas`** (`pip install xatlas` - already done, code
   not written). This is a real, maintained UV-unwrapping library (used by
   actual game tools), not a hand-rolled heuristic: feed it the mesh's real
   vertices+faces, it computes a NEW, well-packed, low-distortion UV layout
   from scratch (ignoring the game's existing packed-for-GPU-efficiency UV).
   Then reuse the existing barycentric-rasterizer code (same approach as
   attempts 1-2) to bake the OLD texture (sampled via the OLD uv, which is
   still valid per-vertex) onto the NEW xatlas-computed 2D layout. This
   should give one continuous, readable chart instead of scattered islands,
   because xatlas is actually built for this and attempts 1-3 were not.
   **This is the concrete next step**, not a vague "try something else." -
   and it only matters for category 1 (photogrammetry scans); categories
   2-4 don't need any of this.

## Decoding without .NET

The on-disk format is **BC7** (see correction at the top - not
`PF_R8G8B8A8`). Decoding BC7 in pure Python works:

```
pip install texture2ddecoder
```
```python
import texture2ddecoder
from PIL import Image
rgba = texture2ddecoder.decode_bc7(payload_bytes, width, height)
Image.frombytes('RGBA', (width, height), rgba).save('out.png')
```

**The remaining question is `payload_bytes`** - which byte range of the
`.uexp` (from a `retoc to-legacy` extraction) actually holds the raw BC7
data, and `width`/`height`/pixel-format to decode it correctly. Confirmed
this session, for the common "single mip, inline payload" case (most small
UI textures, e.g. `T_UI_Note_On_Clinic_Door`, 1440x2048):
- The payload starts at a fixed small offset into the `.uexp` - **143
  bytes** for this asset (found by locating the known `ElementCount`/
  `SizeOnDisk` value via CUE4Parse reflection, then confirming no trailing
  bytes after the payload's expected end matched the file's actual end).
  **This offset is NOT a universal constant** - it depends on how many
  bytes of `FTexturePlatformData`/export-header fields precede it for a
  given asset (texture name length, property count, etc. all shift it) -
  don't hardcode 143 for other textures, re-derive it per-asset the same
  way (or finish the proper struct parser - see "The open bug" below for
  exactly which fields are involved).
- `texture2ddecoder.decode_bc7` gets the **shape** right - confirmed by
  eye: decoding `control_legacy/.../T_UI_Note_On_Clinic_Door.uexp` bytes
  `[143:143+2949120]` as BC7 at 1440x2048 puts every line of text in
  exactly the right place, readable. **The colors are scrambled** - looks
  like a channel-order or colorspace mismatch, not a structural bug (text
  shape/position being correct rules out a wrong offset or wrong
  width/height). A quick `[2,1,0,3]` BGRA swap didn't fix it either (just
  changed which channel is wrong). **Not solved - next session, isolate
  this specifically**: compare against a known-good decode (the CUE4Parse
  PNGs already in `000_WORK/texture_extracted/examples/`) channel-by-channel to find the
  actual mapping, rather than guessing swaps.
- Getting `ElementCount`/`SizeOnDisk`/width/height WITHOUT CUE4Parse at all
  (a real standalone Python struct parser, not using .NET as an oracle)
  is still open - the exact field layout (`FTexturePlatformData` ->
  `FTexture2DMipMap` -> `FByteBulkData`) was fetched from CUE4Parse's own
  C# source in session 1 (see "The dead end" above) and is believed
  correct now that "The open bug" below explains what was missing from
  session 1's attempt (the trailing per-mip `SizeX`/`SizeY`/`SizeZ` fields
  AFTER the bulk payload, not accounted for back then).

## Encoding without .NET

```
pip install texfury
```
```python
import texfury
tex = texfury.Texture.from_image(
    'edited.png', format=texfury.BCFormat.BC7, quality=0.7,
    generate_mipmaps=False, resize_to_pot=False,  # both matter - see below
)
bc7_bytes = tex.data
```
Confirmed this session: for `T_UI_Note_On_Clinic_Door.png` (1440x2048, NOT
power-of-two), this produces exactly **2,949,120 bytes** - which is
`(1440/4) * (2048/4) * 16`, i.e. exactly the original `ElementCount`/
`SizeOnDisk` CUE4Parse reported for the real asset. **Two options matter
for a drop-in replacement**: `generate_mipmaps=False` (the original has
`NumMips=1`, don't add a mip chain it doesn't expect) and
`resize_to_pot=False` (the original is 1440x2048, not a power of two -
letting texfury "fix" that changes the byte count and breaks the
replacement). Keep both as long as the source texture is also
single-mip/non-POT; a multi-mip texture is a different, not-yet-tried case.

## Repacking into the game — the override mechanism works, confirmed live

Real community method, found by actually searching (not guessed): modders
of other UE5 IoStore games use `retoc.exe to-zen` to rebuild a small
`.pak`/`.utoc`/`.ucas` trio containing just the overridden asset(s), at the
same in-game path as the original, dropped into a `~`-prefixed mod folder
that the engine mounts with higher priority and lets shadow the original.
Sources: [UnrealReZen](https://github.com/rm-NoobInCoding/UnrealReZen),
[UE_Modding/UnrealPak.md](https://github.com/Dmgvol/UE_Modding/blob/main/BasicModding/UnrealPak.md),
[Epic forums: Primer on loading pak files at runtime](https://forums.unrealengine.com/t/knowledge-base-primer-loading-content-and-pak-files-at-runtime/536669),
[Epic forums: overriding an asset in a pak file](https://forums.unrealengine.com/t/overriding-or-swapping-out-asset-in-a-pak-file/472404).

**Verified end to end against this actual game, not just read about**:
1. `retoc.exe to-legacy -f "Note_On_Clinic_Door" --version UE5_6 "F:\Games\Townfall_GOG\Townfall\Content\Paks" <outDir>`
   - real `.uasset`/`.uexp` for the asset (as in session 1).
2. Edited the `.uexp` bytes directly (first test: flipped a byte range to
   `0xFF` as a crude, unmistakable marker - not a real repaint, just a
   "did my edit survive" probe).
3. `retoc.exe to-zen --version UE5_6 <outDir> <modDir>\test_P.utoc` - produces
   `test_P.pak` + `test_P.ucas` + `test_P.utoc`.
4. Copied all three into the LIVE game's
   `F:\Games\Townfall_GOG\Townfall\Content\Paks\~mods\` (same folder the
   real text mod already lives in, confirmed this folder is real and
   already used - `clever_play_ua_silent_hill_townfall_UA_0_4_P.pak` sits
   there).
5. Mounted the WHOLE live `Paks` folder (not an isolated test folder - this
   matters, see "The open bug") via CUE4Parse and loaded the texture by its
   normal path.
6. **The decoded PNG showed the exact corruption at the exact byte range I
   introduced** - proof the engine-equivalent loader is reading OUR
   override file, not silently falling back to the original pakchunk0
   copy. Confirmed by eye, not assumed (see the white glitch band in the
   session transcript).
7. Cleaned up (`~mods` only has the real text mod again) - this was always
   meant as a disposable test, not a real content change.

This confirms the override MECHANISM (file placement, naming, mount
priority) genuinely works for an IoStore-resident texture, in this exact
game, right now. What doesn't work yet is a *real* edit - see below.

## The open bug — real BC7 replacement breaks mip parsing

Repeated the exact same procedure as above, but instead of corrupting
random bytes in place, replaced the ENTIRE bulk payload with a
texfury-encoded BC7 blob of a visibly-edited PNG (same byte count,
confirmed - see "Encoding without .NET"). Result: the texture object loads
(package resolves, no exception from finding it) but
`PlatformData.Mips.Length == 0` - CUE4Parse's own Serilog logging (silent
by default - had to add `Serilog.Sinks.Console` and set `MinimumLevel.
Verbose()` to see this at all, it's not printed to plain `Console.Write`
output) surfaced the real reason:

```
[ERR] Could not read Texture2D named T_UI_Note_On_Clinic_Door correctly
CUE4Parse.UE4.Exceptions.ParserException: Invalid bool value (-2144108512)
FAssetArchive Info: .../T_UI_Note_On_Clinic_Door.uasset | Pos:2949659 Length:2949671 (100.0% done)
```

**Isolated properly before concluding anything** - three control tests,
not a guess:
1. Pure unedited passthrough (extract -> to-zen -> deploy, zero edits):
   works, `Mips.Length == 1`. Rules out "to-zen itself is broken."
2. My own Python read-slice-reassemble of the UNCHANGED bytes (open file,
   split at the computed offset, concatenate the two halves back together,
   write): works. Rules out "touching the file via Python breaks it
   somehow."
3. Replace the full payload range with 2,949,120 zero bytes (same length,
   garbage content): **works**, `Mips.Length == 1`, decodes to solid
   black. Rules out "any full-payload replacement breaks it, regardless of
   content."

Only the REAL texfury-encoded content breaks it, and the exception position
(12 bytes before the reported end: `2949671 - 2949659 = 12`) matches
`sizeof(int32) * 3` - exactly `SizeX`/`SizeY`/`SizeZ`, which per
`FTexture2DMipMap`'s real field order (see "The dead end" above) come
**AFTER** the bulk payload, not before. Leading hypothesis, not yet
confirmed: my size-based offset math (`header_len = file_size -
ElementCount`) happened to work for the all-zero test by coincidence of
where the archive's read cursor ends up, but something about the specific
byte content/entropy right at the payload/trailing-fields boundary in the
texfury case causes the archive to mis-track its position by the time it
reaches those trailing `SizeX`/`SizeY`/`SizeZ` fields. Possibly: the real
payload is NOT exactly `ElementCount` bytes contiguous from `header_len`
to EOF the way I assumed - there may be a few more trailing bytes
(the `SizeX/Y/Z` fields themselves, ~12 bytes) that session 1's "fine
pixels overwrote their own trailing struct fields instead of stopping at
the true payload boundary. **Next step, concretely**: before doing another
full-payload replacement, print the exact `OffsetInFile` +
`SizeOnDisk` CUE4Parse reports AND the three trailing `SizeX/SizeY/SizeZ`
int32 values' file positions for the SAME control asset, confirm
`header_len + SizeOnDisk` lands exactly on the first `SizeX` byte (not
past it), and only then splice - don't just retry with a different random
offset guess.

Mount-order note for whoever continues this: verifying a standalone test
mod folder in isolation fails with `ParserException: Found IoStore Package
but global data is missing` - CUE4Parse needs `global.utoc`/`global.ucas`
(the engine reflection/script-object container) mounted alongside, which a
real game install always has next to `~mods`. Mount the WHOLE `Paks`
folder for verification, not just your test output folder, or you'll chase
a fake bug.

## Deliverables so far

- `005_TEXTURES/AssetRegistry.bin` - the extracted asset-path index,
  committed so `search_assets.py` works without re-extracting anything.
- `005_TEXTURES/tools/search_assets.py` - keyword search over it (see
  "Finding an asset from a screenshot").
- `005_TEXTURES/tools/TexExporter/` - the CUE4Parse-based exporter
  (`textures` and `mesh` modes), builds clean with `dotnet build`. **Role
  downgraded this session**: still useful as a cross-check oracle (ground
  truth for width/height/pixel-format/bulk-data-header fields) and for
  mesh+material export (no Python equivalent exists for that yet), but no
  longer the intended path for routine texture decode - that's pip
  (`texture2ddecoder`) now per "Decoding without .NET," once the channel
  and offset issues are fixed.
- Pip packages this session added to the Python environment (not yet
  written into a `requirements.txt` - do that once the pipeline is fully
  working): `texture2ddecoder` (BC7 decode), `texfury` (BC7 encode),
  `trimesh` + `pygltflib` (mesh/UV inspection for the reflatten problem),
  `xatlas` (installed, not yet used - still the planned next step for
  category 1).
- `000_WORK/texture_extracted/PLACARDS/*.png` - 10 textures for the category-1 signs,
  decoded via CUE4Parse in session 1 **before the BC7 correction** - the
  pixels themselves are fine (CUE4Parse did real decompression regardless
  of what the session-1 docs called the format), only the *docs* were
  wrong about what format they started as. Still raw atlas layout, not
  flattened - readable in fragments, not paintable yet.
- `005_TEXTURES/placard_textures.txt` - the 10 texture paths used above,
  reusable as-is for a re-export.
- `005_TEXTURES/experiments/` - the three failed/inconclusive reflatten
  scripts for category 1 (naive projection, frontface-only naive
  projection, BFS edge-unfold), kept for reference rather than silently
  discarded.
- `000_WORK/texture_extracted/examples/` - confirmed-good exports for categories 2-4,
  proof that the pipeline works for the directly-paintable cases:
  `T_ProtestPlacard_NoCEG`/`_JusticeForSouthWell`/`_MoneyWontBringBackMySon`
  (category 2), `T_UI_Note_On_Clinic_Door` and `T_UI_Item_Ex_ZoesLanyard`
  (category 3), `T_TransplantBox_A_D`/`_B_D` (category 4).
