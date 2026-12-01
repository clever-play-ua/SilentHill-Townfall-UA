# Silent Hill: Townfall UA — findings, bugs, solutions

Living document. Updated as work on the localization progresses. The goal
is not to lose knowledge already gained and not to step on the same rake
twice.

---

## 1. Game localization architecture

The game **does not use** the standard Unreal `.locres`. All text (menus,
subtitles, dialogue, notes) lives in one proprietary XML file:

```
Townfall/Content/Townfall/Dialoc/Dialoc_Base.dloc
```

Controlled by a closed-source plugin `Engine/Plugins/NoCode/DialocPlugin`
(undocumented). Structure: `<dloc_database>` → many `<line>` elements,
each with: `locTag` (stable ID), `lineID` (hex, matches the audio file
name in the FMOD bank), `sourceText` (English), and one `<translatedText>`
per **already-existing** language (see section 4 — not every line has all
12 languages!).

Languages in the game (order as in the file): Japanese, French, German,
Russian, Spanish, Italian, Korean, Polish, TraditionalChinese,
LatinAmericanSpanish, SimplifiedChinese, BrazilianPortuguese. There is no
Ukrainian, and (see section 3) it cannot be added as a standalone menu
entry.

The file lives in a **legacy pak** (`pakchunk1-Windows.pak`), not in
IoStore/`.ucas` — so it's edited as plain XML, with no binary asset
parsing needed.

---

## 2. How the mod is built and installed (`~mods`)

Working recipe, empirically confirmed:

- The mod goes into `Townfall/Content/Paks/~mods/<Name>_P.{pak,utoc,ucas}`
- **`.pak` is required** — holds the edited `Dialoc_Base.dloc` (and, since
  version 0.2, patched `.ufont` files too), packed via `repak`:
  `--mount-point ../../../ --version V11 --path-hash-seed 3782250283`
  (these parameters were taken from the game's own native
  `pakchunk1-Windows.pak`)
- **`.utoc`/`.ucas` are required too, even empty.** Without them the
  `~mods` loader doesn't see the mod at all (confirmed: a lone `.pak`
  without `.utoc` is silently ignored). Generated via `retoc to-zen` on an
  empty folder.
- Loose files (just dropping `.dloc` into `Content/` without a pak)
  **don't work** in a Shipping build — tested, didn't work.
- Several features (translation + fonts) can be combined into one
  `.pak` — the engine doesn't care how many logical features are inside
  one pak, as long as the virtual paths don't collide.

Scripts: `002_import_json.py` (JSON → Dialoc XML) →
`003_build_and_deploy.py` (XML + fonts → pak → `~mods`).

---

## 3. Open question: why "Ukrainian" can't just be added as a language

Tried `--mode add-ua` (adding `<translatedText><language>Ukrainian</language>`
as a new block) — the language list in the menu **doesn't change**. The
answer turned up while analyzing a third-party Arabic fan patch (see
below): they also couldn't add "Arabic" as a separate language — they
brute-forced it by overwriting **all 12** existing language slots with
the same Arabic text.

**Conclusion: the language list in the menu is NOT read dynamically from
the `<language>` tags in Dialoc.** It's hardcoded somewhere separate
(probably `DT_Options_Text` or an equivalent, living in a compiled
IoStore asset that can't be edited the same way as the XML). If the list
were read from Dialoc, the Arabic patch authors would have just added one
new tag instead of overwriting all 12.

**Practical solution (currently in use):** overwrite the contents of the
chosen language slot with Ukrainian text + rename the
`UI_Language_<Language>` label (e.g. "Polski" → "Українська") across
**all 12** language blocks at once (this is a separate self-name string,
shown the same way regardless of the current interface language).
Releases 0.3/0.4 target Polish, but since 2026-09-24 this is no longer
hardcoded — `002_import_json.py` accepts `--target-language <any of the
12>`, so which slot gets sacrificed is now up to the user (see the
script's docstring — it also has an important warning about Cyrillic
font coverage for different languages).

### 3.1. Breakdown of three third-party fan patches (Thai + 2 Arabic), 2026-09-24

The user brought three finished patches for comparison:
`TownfallThai_MOD_P` (`~mods`), `3BADIOH_P` (`~mods`, Arabic), and a full
`pakchunk0`/`pakchunk1-Windows.pak` archive patch (also Arabic, placed
directly over the game's original files instead of via `~mods`). All
three use **exactly the same base technique** we do (swapping `.dloc` +
swapping the `.ufont` payload, the same virtual paths) — independent
confirmation that our approach isn't reinventing the wheel, it's the de
facto standard in this fan community.

**The Thai patch — a different font strategy.** Instead of surgically
replacing the 24 "narrow" decorative fonts (like we do) they replaced
**absolutely every** file in `UI/Fonts/` (~46 of them, including
`Noto_Sans_OS`, which we left untouched) with **one font, `Noto Sans Thai
Looped`**, everywhere. Cruder, but more reliable — no need to figure out
which fonts specifically are "narrow" and which already cover the needed
script.

**Arabic `3BADIOH_P` — a third slot-choice option that wasn't on our
list.** They don't touch any of the 12 `<translatedText>` blocks, and
instead rewrite **`<sourceText>`** directly (the English original
itself). Confirmed: `Attack_Grunts_Line0` →
`<sourceText><localisedText>أُوه`. They sacrifice English rather than one
of the translations.

**Arabic, full archive patch — confirms our conclusion #3 above.** The
real Arabic text is poured into **all 12** `<translatedText>` slots
simultaneously, with no new `<language>Arabic</language>` at all —
meaning `add-ua` was a dead end for them too, independent confirmation.

**CORRECTION (2026-09-24, same day):** the conclusion above was **wrong**
— checking only the TrueType `name` table (family/full/postscript name)
missed the substitution, because the patch author kept the original
"Merriweather" name in the metadata while actually merging Arabic glyphs
into the file. The user caught the mistake from an FModel screenshot
(showing all the font folders with the real file count in the `~mods`
pak). Re-checked via file size and a byte-by-byte comparison:
`Merriweather-Regular.ufont` in `3BADIOH_P` is 286,348 bytes vs. 149,128
for the real vanilla one (almost twice as large, differs from the very
first byte). Parsing the `cmap` table confirmed: the Arabic variant has
**253 added codepoints in the U+0600–06FF range** (the Arabic block) on
top of the original Latin+Cyrillic coverage — meaning the font was
genuinely merged, not just renamed. The Arabic text in `3BADIOH_P`
apparently does render correctly (as far as that can be confirmed without
checking RTL/shaping at the engine level — the mere presence of the
glyphs is unambiguously confirmed). The files from both review passes
live in session memory, not in the repo.

**A side finding that matters for OUR OWN `004_font_patch.py`:** during
this re-check, the same `cmap` script was also run against the vanilla
files in the `FONT_REPLACEMENTS` list that we patch as "narrow, no
Cyrillic". The result didn't match the script's docstring. Full check
(2026-09-24, all 24 files in `FONT_REPLACEMENTS`, not just one weight per
family — weights within a family gave identical results, no variance
found):

| Font (vanilla, all weights) | U+0400–04FF block | і/ї/є/ґ | Our conclusion |
|---|---|---|---|
| Merriweather (Regular/Italic/Bold/BoldItalic/Black) | 222/256 | all present | **no patch needed** |
| Vollkorn (Regular/Italic/Semibold) | 220/256 | all present | **no patch needed** |
| Caveat (Regular/SemiBold) | 220/256 | all present | **no patch needed** |
| Roboto_Slab (Light/Regular/Bold/Black) | 255/256 | all present | **no patch needed** |
| LinLibertine_RZ / RZI | 207/256 | all present | **no patch needed** |
| Cambo-Regular | 0/256 | none | patch needed (as expected) |
| CharlesWright1935 | 0/256 | none | patch needed (as expected) |
| Newsreader_14pt (Regular/Italic/Bold/ExtraBold) | 0/256 | none | patch needed (as expected) |
| VP_Type Pixel Hi-Res / Pixel Pro Medium | 0/256 | none | patch needed (as expected) |

So out of the 24 files in `FONT_REPLACEMENTS`, replacement is actually
needed for only **10** (Cambo, CharlesWright, all 4 weights of
Newsreader_OS, both VP_Type pixel files) — 4 font families out of 8. The
remaining **14** (Merriweather ×5, Vollkorn ×3, Caveat ×2, Roboto_Slab
×4, LinLibertine ×2) already cover Cyrillic in vanilla and are being
patched for no reason.

It looks like some of the Google Fonts the game uses (Merriweather,
Vollkorn, Caveat, Roboto Slab, LinLibertine) already ship with full
Cyrillic coverage "out of the box" — the conclusion in
`004_font_patch.py`'s docstring ("None of those have Cyrillic") was based
on a structural signal (no dedicated language folder), not an actual
`cmap` check, and turned out to be wrong for 14 of the 24 patched files.
This isn't breaking for the finished mod (Tinos also has full Cyrillic,
so swapping a working font for another working font isn't a bug), but
the list could be cut in half — right now files that didn't need it are
being patched, which just needlessly changes their visual style to
Tinos. Left untouched for now — needs a decision from the user on
whether to trim the `FONT_REPLACEMENTS` list or leave it as is.

### 3.2. The full font picture after the re-check, 2026-09-24

**Arabic `3BADIOH_P` — ABSOLUTELY ALL 46 font files merged** in the pak
(Cambo, Caveat, CharlesWright, LinLibertine, Merriweather, all 8 weights
of Noto_Sans_OS, all 8 of Noto_Serif_OS, Newsreader_OS, Roboto_Slab,
Russian/Tinos + the pixel one, DotGothic, both VP_Type pixel files,
Vollkorn) — each with exactly the same +253 codepoints of the Arabic
block (U+0600–06FF) added on top of the original set. So their strategy
isn't surgical (like ours, 24 files), but "patch literally every font",
like the Thai patch — but not by replacing with one universal font (like
the Thai patch), rather by honestly merging glyphs into each original
file while keeping its style.

**In `3BADIOH_P` the text lives in `<sourceText>`** (see section 3, point
2) — meaning there's no binding to any specific interface language slot
at all, Arabic is shown regardless of the language selected in-game.

**Checking Polish + the Western European language group (Polish,
English, French, German, Spanish, Italian, LatinAmericanSpanish,
BrazilianPortuguese — 71 unique special characters across all of them)
against the same 24 `FONT_REPLACEMENTS` files:** only **Cambo** (58/71 —
missing 12/18 Polish characters: ą,ć,ę,ś,ź,ż + Ÿ/ÿ) and
**CharlesWright1935** (1/71 — practically nothing) genuinely can't handle
this language group. All other 22 files — **including both VP_Type pixel
fonts and the whole Newsreader_OS family**, which have no Cyrillic at all
(0/256) — fully cover all the Latin diacritics for these 7 languages.
Makes sense: this is Latin with diacritics (Latin Extended-A + Latin-1
Supplement), not a separate script like Cyrillic, so "no Cyrillic" ≠ "no
Polish/French/etc.".

**There is NOT a single font reference in `Dialoc_Base.dloc`** — no
`font`, no `language→font` mapping, nothing, just text (`sourceText` +
12×`translatedText`). The font-to-widget binding is baked into compiled
UMG/Slate assets (not a text config, inaccessible to our pipeline). For
languages with their own font folders (Russian/Japanese/Korean/
Chinese-*), switching apparently happens through UE5's built-in
per-culture Composite Font mechanism (also not a readable config).
Polish and all the Western European languages checked here have no
separate folder/routing at all — they share the same common pool, so the
only lever that ever existed was direct file substitution by virtual
path; there is no config to edit, in principle.

**The game's native English pixel HUD font**
(`VP_Type_-_VP_Pixel_Hi-Res.ufont` / `VP_Type_-_VP_Pixel_Pro_Medium.ufont`)
is internally named **"VP Pixel" / "VP Pixel Pro"** (per the TrueType
`name` table: family="VP Pixel"/"VP Pixel Pro", full="VP Pixel
Hi-Res"/"VP Pixel Pro Medium") — apparently a custom font authored by the
studio, not stock, with no Cyrillic at all. We patch both onto
`Russian/fs-pixel-sans-unicode-regular.ufont`.

**Our `004_font_patch.py::FONT_REPLACEMENTS` — replacement sources from
the `Russian/` folder:**
- **Tinos** (Regular/Italic/Bold) → all text decorative fonts (Vollkorn,
  Merriweather, Newsreader_OS, LinLibertine, Cambo_OS, Caveat,
  CharlesWright, Roboto_Slab), mapped by weight (regular→Regular,
  italic→Italic, bold/semibold/black→Bold)
- **fs-pixel-sans-unicode-regular** → both VP_Type pixel files

---

## 4. BUG (found and fixed): lines without a Polish slot were silently dropped

`002_import_json.py` originally looked for an existing `<translatedText>`
with `language=Polish` and **only overwrote it if found**. Turned out not
every line in the original `Dialoc_Base.dloc` has all 12 languages — for
example combat grunts/interjections (`Attack_Grunts_Line*`) only shipped
with DE/JA/RU. For such lines the Polish slot simply didn't exist, and
the translation was **silently skipped** during the build (~190 lines).

**Fixed:** if the language slot doesn't exist, it is now **created**
(`ET.SubElement`) instead of being skipped. After the fix, `Applied` grew
from 3996 to 4186 (out of 4187 total).

**Takeaway for the future:** when doing any manipulation of Dialoc, never
assume a line has the full set of languages — always check, and be able
to create the missing block on the fly.

---

## 5. Fonts: how Cyrillic was added

### Principle (suggested by analyzing the Arabic patch, see below)
`.ufont` in this game is **raw TTF font bytes** (a 4-byte size prefix +
the standard `sfnt` header `00 01 00 00`), not a wrapped `.uasset`.
There's no DataTable/Blueprint font-selection logic to edit — it's
enough to swap the file's **contents** at the exact same virtual path as
the original. The engine will load the same bytes under the same name.

### What we found out about the game's fonts (via a byte-by-byte scan of `AssetRegistry.bin`)
- Russian/Japanese/Korean/Chinese-Simp/Chinese-Trad have **dedicated font
  folders** — because those writing systems need their own glyphs.
- Polish (and most Latin-alphabet languages in general) **have no
  dedicated folder** — they use the shared decorative Latin fonts:
  Vollkorn, Merriweather, Newsreader_OS, LinLibertine, Cambo_OS, Caveat,
  CharlesWright, Roboto_Slab, plus the pixel HUD fonts
  `VP_Type_-_VP_Pixel_Hi-Res` / `VP_Type_-_VP_Pixel_Pro_Medium`. None of
  them have Cyrillic.
- `Noto_Sans_OS`/`Noto_Serif_OS` were **left untouched** — judging by the
  file size (629 KB per weight), this looks like the full Noto Sans with
  Latin+Cyrillic+Greek coverage "out of the box" — which is exactly why
  the text in the Options menu already rendered correctly without a
  single edit.

### What we did
24 files had their bytes swapped for the game's Russian fonts:
- Text fonts (Vollkorn/Merriweather/Newsreader/LinLibertine/Cambo/Caveat/
  CharlesWright/Roboto_Slab, all weights) → bytes from
  `Russian/Tinos-Bold.ufont` / `Tinos-Italic.ufont` /
  `Tinos-Regular.ufont` (matched by closest weight)
- Pixel HUD fonts (`VP_Type_*`) → bytes from
  `Russian/fs-pixel-sans-unicode-regular.ufont` (already has Unicode
  coverage, matches the pixel style)

Script: `004_font_patch.py` (reused from `003_build_and_deploy.py`).

---

## 6. Analysis of a third-party Arabic patch (2026-09-22)

Took apart a published fan patch, "تعريب لعبة Silent Hill Townfall" (by
ArgusOs), using `repak`/`retoc` tools, for the technique, not the content.

- **Different deployment method:** they don't use `~mods`, they directly
  overwrite the game's native `pakchunk0-Windows.pak`/
  `pakchunk1-Windows.pak`, reusing the original's existing `.utoc`/
  `.ucas`. Less clean/reversible than the `~mods` overlay — we didn't
  adopt this approach.
- Their `pakchunk1-Windows.pak` also contains **exactly one file** —
  `Dialoc_Base.dloc`. Confirms: this is the one and only entry point for
  text translation, our approach is correct.
- The list of `<language>` tags didn't change (still the same 12, no
  "Arabic") — instead they overwrote the text **in all 12 slots**. This
  is what led to the conclusion in section 3 (the language list in the
  menu isn't read dynamically from Dialoc).
- `.ufont` = raw TTF bytecode — this fact is what led to the method for
  adding Cyrillic (see section 5), even though this particular Arabic
  patch didn't change any fonts (apparently Arabic coverage was already
  present in one of the existing "OS" fonts).

Details: `memory/arabic_patch_analysis.md` (session memory).

---

## 7. Грамматика: систематические ошибки перевода и как их ловим

### 7.1. Кличний відмінок "Зоя" — самая частая ошибка
Правильна форма при **прямому зверненні** — **«Зоє»**, а не «Зої».
«Зої» — родовий/давальний відмінок (коректно для «для Зої», «дім Зої»,
«Кому: Зої Елліс» в шапці листа), але **НЕ** для звертання:

| Контекст | ❌ Було | ✅ Треба |
|---|---|---|
| "Zoe?" (звертання) | Зої? | **Зоє?** |
| "Listen, Zoe..." | Послухай, Зої... | Послухай, **Зоє**... |
| "It's Zoe." (самоідентифікація) | Це Зої. | Це **Зоя**. (називний!) |
| "Nurse: Zoe Ellis" (лейбл) | Медсестра: Зої Елліс | Медсестра: **Зоя** Елліс |
| "з медсестрою Zoe Ellis" (узгодження з орудним) | з медсестрою Зої Елліс | з медсестрою **Зоєю** Елліс |
| "To: Zoe Ellis" (шапка листа, давальний) | Кому: Зої Елліс | Кому: Зої Елліс ✓ (це правильно!) |

Знайдено і виправлено **~40 випадків** цієї помилки по всьому файлу
(чанки перекладача 01–10). Перед мерджем кожного нового чанку — **завжди**
перевіряти цю помилку окремо, вона повторюється систематично.

### 7.2. Інші знайдені й виправлені помилки
- Русизми: «быть»→«бути», «Выберіть»→«Виберіть», «вытравлено»→«витравлено»,
  «Сырна»→«Сирна», «Заказ»→«Замовлення», «недостаточно»→«недостатньо»,
  «Иди»→«Іди» (російська літера И замість української І),
  «Капсулы»→«Капсули», «службы»→«служби» (закінчення -ы замість -и)
- Одруківки: «твоєр аптечку»→«твою аптечку»
- **Автоматичні 100%-надійні перевірки** (жодних хибних спрацювань):
  - Наявність літер `ы`, `ъ`, `э` в `ua`-полі — цих літер в українській
    мові не існує взагалі, будь-яке входження = помилка.
  - Слово починається на `И`/`и` — в українській мові `и` ніколи не буває
    на початку слова, завжди `І`/`і`.
  - Кількість `#nl#` в `en` і `ua` не збігається — зламане форматування.
- ⚠️ **Хибні спрацювання, яких треба уникати:** слова «просто», «того» —
  однаково пишуться в обох мовах, це НЕ русизми, не варто їх шукати
  простим словниковим сканом.

### 7.3. Уніфікація термінології та імен (2026-09-22, реліз 0.3)

За прямою вказівкою власника проєкту ("перевір усі терміни і імена,
приведи до єдиного вигляду, манера — сучасна українська") пройдено
файл повністю (усі згадки кожного топоніма/імені, не лише ті, що вже
були відомі як спірні) і зафіксовано єдиний варіант для кожного.
Всього виправлено **40 входжень** у 32 унікальних рядках:

| Термін | Було (варіанти) | Стало | Виправлень |
|---|---|---|---|
| S.W.D.P. (назва об'єкта/катастрофи) | Б.П.Ю.С. / С.В.П.П. / П.П.П.П. / П.В.Й.С. — 4 різні кириличні спроби транслітерації абревіатури, чиє повне розшифрування ніде в грі не дається | **S.W.D.P.** (латиницею — так, як його *вже* послідовно писали в більшості інших рядків: `UI_Minigames_SWDP_Terminal_SWDP`, `DialogueActorName_SWDPBoss`, вивіски камер тощо) | 17 |
| Shorefront (район/клініка) | Узбережжя / Шорфронт / Прибережна / набережна / (подекуди взагалі не перекладено) | **Узбережжя** (найчастіший і смисловий варіант, уже домінував — 20+ входжень) | 9 |
| Haldane Hotel | Голдейн / Галдейн | **Голдейн** (англ. H → укр. Г — усталена традиція, "Hollywood"→"Голлівуд" тощо) | 2 |
| Atlas Way (вулиця в Клара-Вудс) | Атлас-Вей / Атлант-Вей | **Атлант-Вей** (домінував — 7 із 9 згадок, тематично узгоджено з "Atlas Square"→"Атлант-сквер", "Atlas Initiative"→"Атлант") | 3 |
| Dr. Glenn (лікар) | Гленн / Ґленн | **Ґленн** (правопис 2019: іншомовний проривний /g/ передається літерою Ґ, пор. "Bill Gates"→"Білл Ґейтс") | 8 |
| "CEG Tower" (будівля) | вежі CEG (1 рядок) / будівлі CEG (8 рядків) | **будівлі CEG** (вирівняно під домінантний варіант) | 1 |

Додатково знайдено й виправлено 1 розбіжність у прізвищі персонажа:
**Jane Chalmers** — 4 рядки «Чалмерс», 1 рядок (`Close_Ups_Garden_Plaques_5_ExamineText`)
мав «Челмерс» → уніфіковано на «Чалмерс».

Перевірено весь ростер персонажів гри (усі 54 `DialogueActorName_*`:
Zoe, Simon, Richard, Dr. Glenn, Mr. Stewart, Angela, Brian Morris,
Mrs./Joe McKenzie, Mary, Malcolm/Alex Young, Paul, Douglas, Mags, Scott,
Audrey тощо) по кожній згадці в файлі — окрім Chalmers, усі імена вже були
консистентні.

Перевірені й залишені **без змін** (вже консистентні по всьому файлу):
CEG, St. Amelia → Сент-Амелія, Clara Woods → Клара-Вудс, Zoe Ellis → Зоя/
Зої/Зоє (відмінки коректні), Richard Shaw → Річард Шоу, Jessica White →
Джессіка Вайт, Dr. Stevenson → доктор Стівенсон, Brae (South/North/Upper)
→ Саут-Брей/Норт-Брей/Аппер-Брей, Atlas Computers/Locals (бренди — свідомо
залишені латиницею), CEG HQ → офіс CEG, Ordell → Орделл, Roberts →
Робертс, Stewart → Стюарт (усі відмінки), Morris → Морріс, McKenzie →
Маккензі.

Метод: не сліпий find-replace по всьому файлу — кожен термін спершу
виписувався з повним контекстом (усі рядки, де він зустрічається), тоді
обирався варіант, що вже домінує і/або найкраще узгоджується з сучасною
українською традицією транслітерації, і застосовувався **точковим**
заміщенням підрядка в кожному конкретному рядку (щоб не зламати відмінки
там, де вони вже узгоджені правильно).

---

## 8. Політика обсягу перекладу (що я роблю сам / що не роблю)

Докладно в сесійній пам'яті `memory/localization_translation_scope.md`,
коротко:

- **Роблю необмежено:** короткі функціональні UI-рядки, технічний текст,
  метадані/ID-таблиці — незалежно від обсягу.
- **НЕ роблю масово (навіть коротке):** озвучені сюжетні репліки (є
  `speaker`), повноцінні внутрішньоігрові документи/записки з реальною
  прозою, повний корпус оригінальної озвучки.
- Повний список свідомо виключених рядків (з причиною для кожного) —
  `_narrative_excluded.json` в цій папці.

---

## 9. Поточний стан (на 2026-09-22, реліз 0.2)

- Перекладено: **4185 / 4187** рядків (99.95%)
- У зібраному моді покрито: **4186 / 4187** (єдиний пропуск — навмисно
  порожній тест-рядок рушія `UI_Test_DoNotLocalise_BLANKENTRY`)
- Мод: `clever_play_ua_silent_hill_townfall_UA_0_2_P.pak/.utoc/.ucas`,
  один файл-пак на переклад+шрифти, деплоїться через
  `003_build_and_deploy.py`
- Реліз-архіви: `004_RELEASE/clever_play_ua_silent_hill_townfall_UA_0_2.zip`
