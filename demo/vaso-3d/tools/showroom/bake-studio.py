"""Render the actual strip lights to a linear HDR panorama for interactive PBR lighting."""
from pathlib import Path
import math
import bpy
from mathutils import Vector

out=Path(__file__).resolve().parents[2]/'integration/showroom'
bpy.ops.wm.read_factory_settings(use_empty=True)
scene=bpy.context.scene
scene.render.engine='CYCLES'
scene.cycles.samples=12
scene.world=bpy.data.worlds.new('Studio ambient')
scene.world.use_nodes=True
bg=scene.world.node_tree.nodes.get('Background')
bg.inputs[0].default_value=(.27,.28,.30,1)
bg.inputs[1].default_value=.36
def softbox(location,width,height,power,color):
    bpy.ops.mesh.primitive_plane_add(size=2,location=location)
    panel=bpy.context.object
    panel.scale=(width/2,height/2,1)
    panel.rotation_euler=(-Vector(location)).to_track_quat('Z','Y').to_euler()
    m=bpy.data.materials.new('Diffusion panel')
    m.use_nodes=True
    nt=m.node_tree
    node=nt.nodes.new('ShaderNodeEmission')
    node.inputs['Color'].default_value=(*color,1)
    node.inputs['Strength'].default_value=power
    nt.links.new(node.outputs[0],nt.nodes.get('Material Output').inputs[0])
    panel.data.materials.append(m)
softbox((-2,-2.5,2),2.2,3.6,9,(1,.95,.87))
softbox((2.5,-1,.9),1.6,2.5,2.2,(.91,.95,1))
softbox((-.1,2,2.7),2.2,1.8,5.8,(1,.98,.94))
softbox((0,.2,-2),3,3,.5,(.87,.83,.74))
bpy.ops.object.camera_add()
scene.camera=bpy.context.object
scene.camera.data.type='PANO'
scene.camera.data.panorama_type='EQUIRECTANGULAR'
scene.camera.rotation_euler=(math.pi/2,0,0)
scene.render.resolution_x=768
scene.render.resolution_y=384
scene.render.resolution_percentage=100
scene.render.image_settings.file_format='HDR'
scene.render.filepath=str(out/'paper-studio.hdr')
bpy.ops.render.render(write_still=True)

