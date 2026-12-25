# Building Massing Model Skill

An agent skill for generating **verifiable 3D massing models of residential towers** from planning documents — built and used in production for real-estate content work in Guangzhou, Shenzhen and Hong Kong (70+ projects modelled).

The core idea: an AI agent reads Chinese planning approvals, presale licences and floor-plan documents, transcribes footprint / floor count / height / orientation into a strict JSON schema, generates the model parametrically, then **measures the result back against the source values** and iterates until deviation is zero. No hallucinated dimensions: unverified values are marked as such, never invented.

## What's inside

- `SKILL.md` — the agent skill definition (workflow, honesty rules, review gates)
- `scripts/prepare_model.py` — normalizes a hand-transcribed input JSON into a prepared model
- `scripts/validate_model.py` — geometry validation (coverage, self-intersection, floor-height arrays)
- `scripts/build_model_fc.py` — FreeCAD build path (headless), exports DAE for GIS overlay (e.g. Ovital/奥维)
- `scripts/build_model_bl.py` — Blender build path
- `references/` — model schema, runbooks (SketchUp original + FreeCAD/Blender port), validation, appearance control, partition review, GIS-overlay QA
- `examples/` — minimal input plus a full worked example (Yide Residence, Guangzhou) with approved render
- `templates/job.json` — per-project job template

## Pipeline

1. **Transcribe** — planning documents → input JSON (local metric coordinates, x/y plan, z up; lat/lng kept separate from geometry)
2. **Prepare & validate** — `prepare_model.py` + `validate_model.py`; label-space and coverage errors fail loudly instead of being silently patched
3. **Build** — FreeCAD (headless) or Blender parametric generation; DAE export for map overlay
4. **Verify** — bounding-box read-back against source dimensions (target deviation < 0.1 m), orientation and floor-count checks, visual QA in the GIS app

## Rules the skill enforces

- Never fabricate area, floors, height, orientation or coordinates; mark unverified values 待核 (to-verify)
- Example-project parameters are never reused for a new project
- 2D outline and unit partition are human-approved before generation
- Missing values are clarified, never guessed

## Quick start

```bash
pip install shapely
python3 scripts/prepare_model.py examples/minimal-input.json /tmp/prepared.json
python3 scripts/validate_model.py /tmp/prepared.json   # -> {"ok": true, ...}
```

Then point your agent at `SKILL.md` with a real project's planning documents, or build the prepared model with `scripts/build_model_fc.py` (FreeCAD headless, DAE export) / `scripts/build_model_bl.py` (Blender).

## Requirements

Python 3 + Shapely; PyMuPDF optional for PDF reading. FreeCAD 1.1+ (headless) or Blender for the build step.

## License

MIT
