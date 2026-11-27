"""Build the two interactive cup meshes with Cycles ambient occlusion baked into COLOR_0.
Run locally with Blender --background --python-exit-code 1 --python bake-double-wall.py.
The web viewer applies the print separately so the studio light can move across it.
"""
from pathlib import Path
import json
from math import cos, sin, pi, tan, radians, exp
import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "integration/showroom"
models = {m["id"]: m for m in json.loads((ROOT/"data/supplier-models.json").read_text())["models"]}
TAU = 2*pi
N = 144


def section(name, profile, material, overlap=False):
    """Revolve a cross-section in mm, keeping a rear paper lap and continuous print UVs."""
    verts, faces, coords = [], [], []
    for j, (radius, z, v) in enumerate(profile):
        for i in range(N+1):
            u = i/N
            a = TAU*(u-.5)
            # Small soft deviations of the rolled stock, below 0.15 mm.
            r = radius * (1 + .0014*cos(3*a+.04*z) + .0008*sin(7*a-.024*z))
            if overlap:
                r += .32 * exp(-u/.010) * min(1, v*40+.2, (1-v)*40+.2)
            verts.append((r*sin(a)/100, -r*cos(a)/100, z/100))
            coords.append((u,v))
            if i and j:
                k = len(verts)-1
                faces.append((k-N-2,k-N-1,k,k-1))
    mesh=bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    obj=bpy.data.objects.new(name,mesh)
    bpy.context.collection.objects.link(obj)
    mesh.materials.append(material)
    uv=mesh.uv_layers.new(name="Print")
    for polygon in mesh.polygons:
        polygon.use_smooth=True
        for li in polygon.loop_indices:
            uv.data[li].uv=coords[mesh.loops[li].vertex_index]
    mesh.color_attributes.new(name="Occlusion",type="BYTE_COLOR",domain="POINT")
    return obj


def line(r1,z1,r2,z2,count=12):
    return [(r1+(r2-r1)*i/count,z1+(z2-z1)*i/count,i/count) for i in range(count+1)]


def roll(r,z,rx,rz):
    return [(r+rx*cos(TAU*i/32),z+rz*sin(TAU*i/32),i/32) for i in range(33)]


def material(name, color, roughness):
    m=bpy.data.materials.new(name)
    m.use_nodes=True
    bs=m.node_tree.nodes.get("Principled BSDF")
    bs.inputs["Base Color"].default_value=(*color,1)
    bs.inputs["Roughness"].default_value=roughness
    bs.inputs["IOR"].default_value=1.46
    return m


def build(size,brand):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene=bpy.context.scene
    scene.render.engine="CYCLES"
    scene.cycles.samples=12
    m=models[f"cup-{size}oz-double"]
    inner=models[m["innerModelId"]]
    h=m["heightMm"]
    body=h-m["rimDropMm"]
    base=m["footDiameterMm"]/2
    foot=m["exposedBaseHeightMm"]
    t=m["innerPaperThicknessMm"]
    slope=tan(radians(m["innerWallAngleDeg"]))
    sleeve_slope=tan(radians(m["sleeveAngleDeg"]))
    bottom=m.get("sleeveLowerOuterDiameterMm",0)/2 or base+body*slope+m["sleeveThicknessMm"]/cos(radians(m["sleeveAngleDeg"]))-(body-foot)*sleeve_slope
    top=bottom+(body-foot)*sleeve_slope
    opening=(m.get("mouthInnerDiameterMm") or inner["mouthInnerDiameterMm"])/2
    mouth=m["rimOuterDiameterMm"]/2
    roll_h=m["rollDiameterMm"]/2
    floor=m["bottomRecessMm"]
    sleeve=material("Print",(1,1,1),.6)
    white=material("Unprinted paper",(.89,.875,.835),.81)
    lining=material("Interior coating",(.86,.83,.76),.62)
    objects=[
        section("printed sleeve",line(bottom,foot,top,body,28),sleeve,True),
        section("white foot",line(base,0,base+foot*slope,foot+.7),white),
        section("rolled lip",roll((opening+mouth)/2,h-roll_h,(mouth-opening)/2,roll_h),white),
        section("outer neck",line(top,body,(mouth+opening)/2,h-roll_h,5),white),
        section("inner cup",line(opening,h-roll_h,base+floor*slope-t,floor,30),lining),
        section("floor",line(base+floor*slope-t,floor,.001,floor+.04,14),lining),
        section("bottom",line(.001,floor-.48,base+floor*slope-t,floor-.48,14),white),
        section("recess",line(base+floor*slope-t,floor-.48,base-t,.3),white),
        section("foot curl",roll(base-t*.5,.3,t*.52,.32),white),
        section("sleeve return",roll(bottom-.55,foot+.55,.56,.56),white),
        section("sleeve underside",line(base+foot*slope,foot+.45,bottom-.55,foot+.47,4),white),
    ]
    # The inner face and disk are wound inward so the cavity bakes with the actual rim and floor.
    for obj in objects:
        obj.select_set(True)
    bpy.context.view_layer.objects.active=objects[0]
    materials=[sleeve,white,lining]
    for mat in materials:
        nt=mat.node_tree
        ao=nt.nodes.new("ShaderNodeAmbientOcclusion")
        ao.inputs["Distance"].default_value=.6
        ao.samples=48
        ramp=nt.nodes.new("ShaderNodeMapRange")
        ramp.inputs["To Min"].default_value=.42
        nt.links.new(ao.outputs["AO"],ramp.inputs["Value"])
        emission=nt.nodes.new("ShaderNodeEmission")
        nt.links.new(ramp.outputs["Result"],emission.inputs["Color"])
        nt.links.new(emission.outputs[0],nt.nodes.get("Material Output").inputs["Surface"])
    scene.render.bake.target='VERTEX_COLORS'
    bpy.ops.object.bake(type='EMIT')
    for mat in materials:
        nt=mat.node_tree
        nt.links.new(nt.nodes.get("Principled BSDF").outputs[0],nt.nodes.get("Material Output").inputs["Surface"])
    bpy.ops.export_scene.gltf(filepath=str(OUT/f"{brand}-cycles.glb"),export_format="GLB",use_selection=True,
        export_vertex_color="ACTIVE",export_all_vertex_colors=True,export_attributes=False)
    print("CYCLES BAKED",brand,flush=True)

for size,brand in [(9,"dolce"),(12,"shell")]:
    build(size,brand)

