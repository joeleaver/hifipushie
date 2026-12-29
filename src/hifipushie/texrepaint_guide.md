# Texture repaint: redo a generated texture like a texture artist

For models whose colour came from the concept -> Gaussian splats -> fused sculpt -> artist retopo -> bake path. Their
maps are a good START but low-res (splats rendered at 512-768 px), sometimes WRONG on sides the concept never showed
(the image-to-3D model invents a back), and full of diffusion smears (half-letters, melted pictograms). A texture
artist doesn't fix pixels: they read the model as regions and materials, paint each cleanly from the concept, and
redraw graphics.

## Steps (call_tool names)
1. `texrepaint_start(name, glb, turnaround, concept, image, cover, invented)`: registers each turnaround panel to the
   model's silhouette (red outlines: every one must sit on its figure; the front fixes scale and ground line, side and
   back slide only sideways). Proposes a palette from the art where it lands on the model.
2. `texrepaint_regions(name, materials)`: name what a painter would paint separately: base clay, patches, pads, horns,
   pupils. colour = the LIT colour in the concept (shading splits one paint into two palette entries: merge them).
   Small dark features get `zones` (height fractions) so shadows under the body don't read as pupils or hooves.
   Read the contradictions: texture X where the art shows Y, with where and how big. They are fixed by the art;
   what no view shows keeps the texture's reading (the report gives the unseen share per material: say so).
3. `texrepaint_paint(name, keep=[...])`: 4K colour, normal (sculpt kept + material detail), roughness. Painted face
   details (eyes, nostrils, a mouth line) are not regions: point at them with `texrepaint_look` and `keep` them.
4. Graphics: `texrepaint_face(name, part)` shows the face front-on with numbered corners; read the same corners off
   the concept; `texrepaint_decal(...)` redraws it as flat colours with clean shapes. An image model's redraw can be
   passed as `graphic` instead.
5. `texrepaint_render(name)`: before / after, same cameras; judge beside the turnaround, not beside the old texture.

## Traps (each found on Mabel / Scraps / Hettie / Scraps' kart)
- Turnaround backdrops share the character's colours: registration uses the model's OWN texture as the target
  (colour agreement), never a border-colour matte.
- LOD copies share the UVs: texels belong to LOD0 (else the sign's face was LOD1's and came out empty).
- Fused parts can carry flipped normals: a decal face is chosen by position (front half of the plate), not normal.
- A graphic's UV island may be tiny (the kart sign: ~300 x 300 texels at 4K): the decal is clean but its sharpness is
  capped by the island; give hero graphics more UV space at the retopo stage.
- Lightness is half-weighted when classifying, so close values (taupe vs charcoal) flip with baked shading: separate
  them by zones, not by tuning colours.

## Tool reference

### `texrepaint_start`
texrepaint_start(name, glb, turnaround, concept=None, image=None, cover=None, invented=None, views=None, k=8)

Start a repaint: copy the model (GLB with UVs and its generated maps) and the concept art, register each
turnaround panel (front | side | back; side = the character's left, facing left) to the model's own silhouette,
propose the painter's palette (colours of the art where it lands on the model). image: the map to redo (default
the one most triangles use); cover / invented: the bake's masks (texels the bake really hit / invented), so the
texture is trusted less there. Shows the registration (model outlines in red on the sheet) and the palette.

### `texrepaint_regions`
texrepaint_regions(name, materials, sigma=None, authority=3.0, min_area_cm2=2.0)

Read the texture as REGIONS: each texel's material from the generated texture and from the art (projected),
smoothed on the surface (sigma m, default 0.5 % of the height), the art outvoting the texture where it sees the
texel squarely. materials: [{name, colour [r,g,b] (0-255), kind (clay|gloss|horn|metal|wood|paint|flat), rough, paint
[r,g,b], keep_texture, zones [[z0,z1]] (height fractions), near {"parts": [names], "within": metres}, ignore (another part's colour: an eyeball, a held
prop)}]. Returns the sheet (concept | texture | texture read |
concept read | regions per view, contradictions outlined red) and the contradictions: where the texture has one
material and the art shows another (fixed by the art), plus what no view of the art shows (texture kept).

### `texrepaint_look`
texrepaint_look(name, view="front", crop=None, image=None)

A gridded view (front|back|side|side_r) of the model with its generated map (image="after": the repaint):
grid every 10 px, red every 50, in the pixels keep points use. crop [x0,y0,x1,y1] zooms x3.

### `texrepaint_paint`
texrepaint_paint(name, res=4096, detail=1.0, sharp=10.0, drift=0.035, bump=1.6, keep=None, brush=None)

Paint the maps at res (4K): flat-but-alive base colours measured from the art, clean region edges, each
material's fine detail (clay fingerprints, horn bands, wood grain, metal wear) in colour, roughness and the normal
map (the sculpted normal kept). keep: painted details to keep from the generated map, e.g. eyes, nostrils, a mouth
line: [{"view": "front", "px": [x, y], "r": 0.03, "why": "eye"}] (px read off texrepaint_look) or {"at": [x,y,z]}.
brush: the same points with "material": paint that material there (a lip crevice that kept the sculpt's dark
colour, a smear the regions kept).

### `texrepaint_face`
texrepaint_face(name, part)

A graphic-carrying part's face (a sign, a number plate) front-on as the generated texture shows it, its outline
corners numbered (top first, clockwise): read the same corners off the concept for texrepaint_decal.

### `texrepaint_decal`
texrepaint_decal(name, part, concept, concept_pts, k=4, colours=None, graphic=None, why="")

Redraw a part's graphic as a clean decal: the concept's graphic warped onto the face (concept_pts: exactly 3, the corners
texrepaint_face numbers), posterised to k flat colours (or the given colours), shapes smoothed, specks and anti-alias halos
removed, laid on the 4K map. graphic: an RGBA image in the face's canvas instead (e.g. from an image model).

### `texrepaint_render`
texrepaint_render(name, views=None, hide=None)

EEVEE renders of the repainted asset before (generated maps) and after (the repaint), same cameras: a sheet with
before over after per view. hide: object names to leave out (stray helpers).
