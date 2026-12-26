import bpy, sys, math, random
out=sys.argv[-1]
bpy.ops.wm.read_factory_settings(use_empty=True)
def image(name, kind, side):
    im=bpy.data.images.new(name, side, side, alpha=True); px=[0.0]*(side*side*4)
    for y in range(side):
        for x in range(side):
            i=4*(y*side+x)
            if kind=='colour': c=((x+.5)/side, (y+.5)/side, .25 if (x//8+y//8)%2 else .75, 1)
            else: c=((.5+.4*math.sin(2*math.pi*(x+.5)/side)), .5+.3*math.sin(2*math.pi*(y+.5)/side), .9, 1)
            px[i:i+4]=c
    im.pixels=px; im.pack(); return im
def mat(name, cm=None, nm=None, colour=None, tint=None, pic=None, bump=None):
    m=bpy.data.materials.new(name); m.use_nodes=True; t=m.node_tree; b=next(n for n in t.nodes if n.type=='BSDF_PRINCIPLED')
    def tex(im, mp, data):
        n=t.nodes.new('ShaderNodeTexImage'); n.image=im
        if data: im.colorspace_settings.name='Non-Color'
        if mp:
            uv=t.nodes.new('ShaderNodeTexCoord'); q=t.nodes.new('ShaderNodeMapping')
            q.inputs['Location'].default_value=(*mp[0],0); q.inputs['Rotation'].default_value=(0,0,mp[1]); q.inputs['Scale'].default_value=(*mp[2],1)
            t.links.new(uv.outputs['UV'],q.inputs['Vector']); t.links.new(q.outputs['Vector'],n.inputs['Vector'])
        return n
    if pic: t.links.new(tex(pic,cm,False).outputs['Color'], b.inputs['Base Color'])
    if colour: b.inputs['Base Color'].default_value=(*colour,1)
    if bump:
        k=t.nodes.new('ShaderNodeNormalMap'); k.inputs['Strength'].default_value=.7
        t.links.new(tex(bump,nm,True).outputs['Color'],k.inputs['Color']); t.links.new(k.outputs['Normal'],b.inputs['Normal'])
    return m
C,N=image('colour','colour',64),image('knit','bump',32)
mats=[mat('Knit',((.1,.2),.5,(1,1)),((.3,-.1),math.radians(30),(6,4)),pic=C,bump=N), mat('Tiled',((0,0),0,(3,3)),((0,0),0,(3,3)),pic=C,bump=N), mat('Plain red',colour=(.8,.05,.02)), mat('Plain knit',nm=((0,0),0,(5,5)),colour=(.02,.03,.2),bump=N)]
random.seed(4)
for i,m in enumerate(mats):
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=6,y_subdivisions=6,size=1,location=(i*1.5,0,0)); o=bpy.context.object; o.name=o.data.name=m.name; o.data.materials.append(m)
bpy.ops.export_scene.gltf(filepath=out, export_format='GLB', export_image_format=sys.argv[-2])
