# HIRA character images

`hira.webp` (fallback for every pose) and `hira-<pose>.webp` for: idle, welcome, explain, point-right, report,
thumbs-up, thinking, attention, concerned, celebrate, calendar, documents, handover, avatar. Square WebP, 1024 px
is plenty.

After adding or replacing a file, run `npm run images` in `frontend/`: it writes 64 to 512 px copies with a
transparent background to `generated/` and lists them in `src/generated/images.json`. A missing file falls back
to `hira.webp`, then to a "HI" initials avatar, never a broken image. Which pose appears where: docs/DESIGN.md.
