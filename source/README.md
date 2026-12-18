# Rendering it again

The website does not need this folder. It holds everything used to make the pictures in `assets/cinema` and `assets/film`, in case something has to change.

Needs Blender 5.1, ffmpeg, and Python with `numpy` and `pillow`. Commands run from this folder, and `work/` stands for any empty folder with about 8 GB free. The scripts use an AMD graphics card (`HIP`). On an NVIDIA card, change `HIP` to `OPTIX` in the three Blender scripts that set it.

## The clapperboard

1. Lettering: run the site locally, open `/source/textures/slate_labels.html` and save both pictures in `work/tex`. The name and the labels are text in that file.
2. Chalk: `python textures/slate_chalk.py work/tex`
3. Render the three passes for wide and for tall screens. This takes about an hour and a half on a fast card, and it continues where it stopped if it is interrupted.

```
blender -b --factory-startup -P blender/slate.py -- --tex work/tex --out work/key_w   --pass key   --range 0 364   --res 1     --spp 64
blender -b --factory-startup -P blender/slate.py -- --tex work/tex --out work/spill_w --pass spill --range 214 364 --res 0.5   --spp 48
blender -b --factory-startup -P blender/slate.py -- --tex work/tex --out work/matte_w --pass matte --range 214 364 --res 0.5   --spp 32
blender -b --factory-startup -P blender/slate.py -- --tex work/tex --out work/key_t   --pass key   --aspect tall --range 0 364   --res 0.667 --spp 64
blender -b --factory-startup -P blender/slate.py -- --tex work/tex --out work/spill_t --pass spill --aspect tall --range 214 364 --res 0.334 --spp 48 --floor 0.1
blender -b --factory-startup -P blender/slate.py -- --tex work/tex --out work/matte_t --pass matte --aspect tall --range 214 364 --res 0.334 --spp 32
python blender/pack_opening.py work ../assets/film/opening-wide.mp4 --aspect wide --crf 21 --preset slower
python blender/pack_opening.py work ../assets/film/opening-tall.mp4 --aspect tall --crf 21 --preset slower
```

Use full paths for `--tex` and `--out`: Blender resolves them from its own folder.

The film inside the clapperboard is not part of these renders. The website puts it there live, so a new reel in `js/config.js` shows up inside it without rendering anything.

## The room

```
blender -b --factory-startup -P blender/cinema_bake.py -- --out work/room --bake S,H,T,PX,F --pano S,H,T,PX,F --spp 1024
python blender/cinema_export.py work/room ../assets/cinema
python textures/make_textures.py ../assets/cinema
```

The shape of the room is in `blender/cinema_geo.py`. Its measurements have to agree with `js/world/layout.js`.

The light is baked once per group of lamps, so the website can fade each group: S is light from the screen, H the wall lamps, T the footlights, PX the picture lights and small lamps, F the cove and ceiling lights.

## The sunset film

```
blender -b --factory-startup -P blender/film.py -- --out work/film --range 0 204
python blender/grade_film.py work/film ../assets/film/reel.mp4
```
