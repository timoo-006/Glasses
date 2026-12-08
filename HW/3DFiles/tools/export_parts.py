"""Export all print parts of the Fusion design "Glasses" into this repository.

Run it in Fusion (Utilities > Scripts and Add-Ins, or through the Fusion MCP
"script" call) while the design "Glasses" is open. It writes:

  HW/3DFiles/Glasses.f3d                  Fusion archive of the whole design
  HW/3DFiles/print/Glasses_<Body>.stl     one binary STL per print part, high refinement
  HW/3DFiles/lenses/Plexi_Lens_<L|R>.stl  lens bodies, input for tools/lens_template.py

Fusion works in cm internally, but the STL files are written in mm.

To export only some parts (much faster), list their body names in ONLY, for
example ONLY = ['PCB_Cover']. Set WRITE_F3D = False to skip the slow Fusion
archive; write it at least once before committing.
"""
import os

import adsk.core
import adsk.fusion

# Fallback when the script is run without a file path (for example pasted into
# the Fusion MCP). Adjust to your own clone if needed.
REPO_CAD_FALLBACK = '/Users/timooswald/Documents/HS26/IIP/Repo/HW/3DFiles'

PRINT_PARTS = [
    'Frame_Front', 'Frame_Back', 'Frame_Ext_R',
    'Temple_L', 'Temple_L_Tail', 'Temple_R',
    'PCB_Cover', 'Battery_Cover', 'Camera_Cover',
]
LENSES = ['Plexi_Lens_L', 'Plexi_Lens_R']

# Empty list = export everything. Otherwise only these body names.
ONLY = []
WRITE_F3D = True

# After some timeline recomputes Fusion renames the camera cover body.
RENAME = {'CC_Side': 'Camera_Cover', 'Camera_Cover_Base': 'Camera_Cover'}


def cad_dir():
    try:
        here = os.path.dirname(os.path.abspath(__file__))
        cand = os.path.dirname(here)
        if os.path.basename(here) == 'tools' and os.path.isdir(os.path.join(cand, 'print')):
            return cand
    except NameError:
        pass
    return REPO_CAD_FALLBACK


def run(_context):
    app = adsk.core.Application.get()
    design = adsk.fusion.Design.cast(app.activeProduct)
    if design is None:
        raise RuntimeError('No active Fusion design.')
    root = design.rootComponent

    for body in root.bRepBodies:
        if body.name in RENAME:
            body.name = RENAME[body.name]

    bodies = {b.name: b for b in root.bRepBodies}
    wanted = lambda n: not ONLY or n in ONLY
    missing = [n for n in PRINT_PARTS + LENSES if wanted(n) and n not in bodies]
    if missing:
        raise RuntimeError('Bodies not found: ' + ', '.join(missing))

    base = cad_dir()
    out_print = os.path.join(base, 'print')
    out_lens = os.path.join(base, 'lenses')
    os.makedirs(out_print, exist_ok=True)
    os.makedirs(out_lens, exist_ok=True)

    em = design.exportManager
    written = []

    def stl(body, path):
        opt = em.createSTLExportOptions(body, path)
        opt.isBinaryFormat = True
        opt.meshRefinement = adsk.fusion.MeshRefinementSettings.MeshRefinementHigh
        em.execute(opt)
        written.append(path)

    for name in filter(wanted, PRINT_PARTS):
        stl(bodies[name], os.path.join(out_print, 'Glasses_' + name + '.stl'))
    for name in filter(wanted, LENSES):
        stl(bodies[name], os.path.join(out_lens, name + '.stl'))

    if WRITE_F3D:
        f3d = os.path.join(base, 'Glasses.f3d')
        em.execute(em.createFusionArchiveExportOptions(f3d, root))
        written.append(f3d)

    print('Exported %d files to %s' % (len(written), base))
    for p in written:
        print('  ' + os.path.relpath(p, base))
