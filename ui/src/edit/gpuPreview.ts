import response from "./displayResponse.ts"
// Display only. Never feed estimates to a save, sidecar or second interpolation.
export type Anchor={control:string; value:number; image:HTMLImageElement}
export type Correction={gain:number; coefficients:number[]; prior?:number[]; tonal?:number}
export type GpuDraft={correction?:Correction; tables:number[][]; anchor?:Anchor; weight:number}

const bounds:Record<string,number>={Temperature:1200,Tint:30,Highlights2012:60,Shadows2012:60,Exposure2012:0.8}
export function bracket(control:string,base:number,value:number,anchor?:Pick<Anchor,"control"|"value">) {
  if(!anchor || anchor.control!==control || !Object.hasOwn(bounds,control)) return 0
  const span=anchor.value-base
  if(!span || Math.abs(span)>bounds[control] || (control==="Temperature" && Math.abs(span)>base*.18)) return 0
  const w=(value-base)/span
  return w>0 && w<=1 ? w : 0
}

// Display-space response measured with Adobe previews on Sony α7 III and α7R II previews.
// Limit it to the measured controls and range. Never extrapolate a large move.
const step:Record<string,number>={Temperature:480,Tint:15,Highlights2012:34,Shadows2012:35,Exposure2012:.42}
const secondaryStep:Record<string,number>={Temperature:440,Tint:14,Highlights2012:32,Exposure2012:.38}
export function correction(camera:string|undefined|null,control:string,base:number,value:number) {
  const model=camera?.trim().toUpperCase()
  if(!Object.hasOwn(step,control)) return
  if(model!=="ILCE-7M3" && model!=="ILCE-7RM2") return
  const delta=value-base
  const secondary=model==="ILCE-7RM2" && control!=="Shadows2012"
  const unit=secondary ? secondaryStep[control] : step[control]
  if(!Number.isFinite(delta) || !delta || Math.abs(delta)>unit*1.25) return
  if(control==="Temperature" && (base<(secondary?3000:4000) || base>8500)) return
  const gain=Math.abs(delta)/unit*(control==="Temperature"?6000/base:1)
  const coefficients=response[((secondary?"rm2":"")+control+Math.sign(delta)) as keyof typeof response]
  const prior=model==="ILCE-7M3" && control==="Shadows2012"
    ? (delta<0 ? response.negativePrior : response.positivePrior) : undefined
  const tonal=control==="Shadows2012" ? -1 : control==="Highlights2012" ? 1 : 0
  return {gain,coefficients,prior,tonal}
}

// Sample at all possible 8-bit inputs. Equivalent to the existing sRGB
// component transfer, with no per-frame upload of the photograph.
export function transferBytes(tables:number[][]) {
  const lut=new Uint8ClampedArray(256*4)
  for(let channel=0;channel<3;channel++) {
    const curve=tables[channel]
    for(let j=0;j<256;j++) {
      const x=j*(curve.length-1)/255, k=Math.floor(x)
      lut[j*4+channel]=255*(curve[k]+(x-k)*(curve[Math.ceil(x)]-curve[k]))
    }
  }
  return new Uint8Array(lut.buffer)
}

// Seven global features interpolate the response of the 24 local features.
// Build the histogram once per decoded frame, outside the drag loop.
export function sceneWeights(bytes:Uint8ClampedArray) {
  const bins=new Uint32Array(766)
  const count=bytes.length/4
  let sum=0,squares=0,bright=0,clipped=0
  for(let i=0;i<bytes.length;i+=4) {
    const v=bytes[i]+bytes[i+1]+bytes[i+2]
    bins[v]++
    sum+=v
    squares+=v*v
    if(v>705) bright++
    if(v>765*.98) clipped++
  }
  function quantile(q:number) {
    let seen=0
    for(let i=0;i<bins.length;i++) if((seen+=bins[i])>=q*count) return i/765
    return 1
  }
  const mean=sum/count/765
  const deviation=Math.sqrt(Math.max(0,squares/count/(765*765)-mean*mean))
  return [1,Math.min(1,Math.sqrt(bright/(.06*count))),(quantile(.95)-.8)*4,
    (quantile(.99)-.9)*5,(mean-.5)*3,(deviation-.25)*6,Math.min(1,2*clipped/count)]
}

// The display fit can extrapolate a strong color cast on nearly black frames.
// Constrain the draft only. Keep the full adjustment in the paused proof.
export function tonalLimits(tonal:number,scene?:number[]) {
  if(!tonal || !scene) return [1,0]
  const p99=scene[3]/5+.9, mean=scene[4]/3+.5
  const unit=(v:number)=>Math.min(1,Math.max(0,v))
  const signal=unit((p99-.04)/.12)
  const lowKey=unit((.46-mean)/.18)*unit((.95-p99)/.075)
  return [signal,tonal*.45*lowKey]
}

// Sample the uploaded texture. A second drawImage of a DOM image can
// read transparent black during WebKit's first paint, even after load.
function sampleScene(g:WebGL2RenderingContext,texture:WebGLTexture|null,width:number,height:number) {
  const source=g.createFramebuffer()
  const target=g.createFramebuffer()
  const tile=g.createRenderbuffer()
  try {
    if(!source || !target || !tile || !texture) return
    g.bindFramebuffer(g.READ_FRAMEBUFFER,source)
    g.framebufferTexture2D(g.READ_FRAMEBUFFER,g.COLOR_ATTACHMENT0,g.TEXTURE_2D,texture,0)
    g.bindFramebuffer(g.DRAW_FRAMEBUFFER,target)
    g.bindRenderbuffer(g.RENDERBUFFER,tile)
    g.renderbufferStorage(g.RENDERBUFFER,g.RGBA8,256,256)
    g.framebufferRenderbuffer(g.DRAW_FRAMEBUFFER,g.COLOR_ATTACHMENT0,g.RENDERBUFFER,tile)
    if(g.checkFramebufferStatus(g.READ_FRAMEBUFFER)!==g.FRAMEBUFFER_COMPLETE ||
       g.checkFramebufferStatus(g.DRAW_FRAMEBUFFER)!==g.FRAMEBUFFER_COMPLETE) return
    g.blitFramebuffer(0,0,width,height,0,0,256,256,g.COLOR_BUFFER_BIT,g.NEAREST)
    g.bindFramebuffer(g.READ_FRAMEBUFFER,target)
    const pixels=new Uint8Array(256*256*4)
    g.readPixels(0,0,256,256,g.RGBA,g.UNSIGNED_BYTE,pixels)
    if(g.getError()!==g.NO_ERROR || !pixels[3]) return
    return sceneWeights(new Uint8ClampedArray(pixels.buffer))
  } finally {
    g.bindFramebuffer(g.FRAMEBUFFER,null)
    g.bindRenderbuffer(g.RENDERBUFFER,null)
    g.deleteFramebuffer(source)
    g.deleteFramebuffer(target)
    g.deleteRenderbuffer(tile)
  }
}

export function resolveResponse(c:number[],scene?:number[],prior?:number[]) {
  const output=new Float32Array(72)
  if(c.length===48) output.set(c)
  else if(scene && scene.length===7 && c.length===504) {
    for(let k=0;k<7;k++) for(let j=0;j<72;j++) output[j]+=scene[k]*c[k*72+j]
    if(prior) {
      // The prior was strongest on reductions with bright highlights.
      // Fade it out in dim scenes where the old response was too weak.
      const t=scene[1]
      const influence=prior===response.negativePrior ? Math.min(1,(t/.95)**6) : Math.min(.24,scene[6]*.7)
      for(let i=0;i<72;i++) {
        const previous=i<48 ? prior[i]*(1-t)+prior[i+48]*t : 0
        output[i]+=influence*(previous-output[i])
      }
    }
  } else return
  return output
}

export function createRenderer(canvas:HTMLCanvasElement) {
  const g=canvas.getContext("webgl2",{alpha:false,antialias:false,depth:false,stencil:false,preserveDrawingBuffer:true})
  if(!g) return
  const program=g.createProgram()
  if(!program) return
  function compile(type:number,src:string) {
    const shader=g!.createShader(type)
    if(!shader) throw Error("Shader unavailable")
    g!.shaderSource(shader,src)
    g!.compileShader(shader)
    g!.attachShader(program!,shader)
    g!.deleteShader(shader)
  }
  compile(g.VERTEX_SHADER,`#version 300 es
    out vec2 uv;
    void main(){
      vec2 p=vec2((gl_VertexID<<1)&2,gl_VertexID&2);
      uv=vec2(p.x,1.-p.y);
      gl_Position=vec4(p*2.-1.,0.,1.);
    }`)
  compile(g.FRAGMENT_SHADER,`#version 300 es
    precision highp float;
    uniform sampler2D photo,endpoint,curve;
    uniform float weight,gain,spill,signalScale;
    uniform vec3 coeff[24];
    in vec2 uv;
    out vec4 color;
    void main(){
      vec3 c=textureLod(photo,uv,0.).rgb;
      if(weight>0.){
        color=vec4(mix(c,texture(endpoint,uv).rgb,weight),1.);
      }else if(gain>0.){
        vec3 lum=vec3(.213,.715,.072);
        float y=dot(c,lum), d=y-dot(textureLod(photo,uv,6.).rgb,lum);
        float r=c.r-y,b=c.b-y;
        vec3 shift=coeff[0]+y*(coeff[1]+y*(coeff[2]+y*(coeff[3]+y*coeff[4])))
          +r*coeff[5]+b*coeff[6]+d*(coeff[7]+d*coeff[8]+y*coeff[9]+y*y*coeff[10]+d*d*coeff[11])
          +y*r*coeff[12]+y*b*coeff[13]+max(y-.85,0.)*coeff[14]+max(.15-y,0.)*coeff[15];
        float broad=y-dot(textureLod(photo,uv,8.).rgb,lum);
        float fine=y-dot(textureLod(photo,uv,4.).rgb,lum);
        shift+=broad*(coeff[16]+y*coeff[17]+broad*coeff[18]+y*y*coeff[19])
              +fine*(coeff[20]+y*coeff[21]+fine*coeff[22]+y*y*coeff[23]);
        float fade=spill<0. ? smoothstep(.48,.75,y) : 1.-smoothstep(.32,.62,y);
        float strength=signalScale*(1.-abs(spill)*fade);
        color=vec4(clamp(c+gain*strength*clamp(shift,-.2,.2),0.,1.),1.);
      }else{
        ivec3 k=ivec3(c*255.+.5);
        color=vec4(texelFetch(curve,ivec2(k.r,0),0).r,texelFetch(curve,ivec2(k.g,0),0).g,
                   texelFetch(curve,ivec2(k.b,0),0).b,1.);
      }
    }`)
  g.linkProgram(program)
  if(!g.getProgramParameter(program,g.LINK_STATUS)){g.deleteProgram(program);return}
  g.useProgram(program)
  g.disable(g.DITHER)
  const weight=g.getUniformLocation(program,"weight")
  const gain=g.getUniformLocation(program,"gain")
  const signalScale=g.getUniformLocation(program,"signalScale")
  const spill=g.getUniformLocation(program,"spill")
  const coeff=g.getUniformLocation(program,"coeff[0]")
  const textures=["photo","endpoint","curve"].map((name,i)=>{
    const tex=g.createTexture()
    g.activeTexture(g.TEXTURE0+i)
    g.bindTexture(g.TEXTURE_2D,tex)
    g.texParameteri(g.TEXTURE_2D,g.TEXTURE_WRAP_S,g.CLAMP_TO_EDGE)
    g.texParameteri(g.TEXTURE_2D,g.TEXTURE_WRAP_T,g.CLAMP_TO_EDGE)
    g.texParameteri(g.TEXTURE_2D,g.TEXTURE_MIN_FILTER,i===0 ? g.LINEAR_MIPMAP_NEAREST : g.NEAREST)
    g.texParameteri(g.TEXTURE_2D,g.TEXTURE_MAG_FILTER,g.NEAREST)
    g.texImage2D(g.TEXTURE_2D,0,g.RGBA,1,1,0,g.RGBA,g.UNSIGNED_BYTE,null)
    g.uniform1i(g.getUniformLocation(program,name),i)
    return tex
  })
  let scene:number[]|undefined
  let current:HTMLImageElement|undefined, end:HTMLImageElement|undefined
  return {
    draw(image:HTMLImageElement,draft:GpuDraft) {
      const w=image.naturalWidth,h=image.naturalHeight
      if(!w || !h || Math.max(w,h)>4096 || w*h>10000000 || g.isContextLost()) return false
      if(current!==image) {
        canvas.width=w;canvas.height=h
        g.viewport(0,0,w,h)
        g.activeTexture(g.TEXTURE0)
        g.texImage2D(g.TEXTURE_2D,0,g.RGBA,g.RGBA,g.UNSIGNED_BYTE,image)
        g.generateMipmap(g.TEXTURE_2D)
        scene=undefined
        current=image
      }
      const ref=draft.anchor?.image
      const mix=ref && ref.naturalWidth===w && ref.naturalHeight===h ? draft.weight : 0
      if(mix && ref && ref!==end) {
        g.activeTexture(g.TEXTURE1)
        g.texImage2D(g.TEXTURE_2D,0,g.RGBA,g.RGBA,g.UNSIGNED_BYTE,ref)
        end=ref
      }
      const fit=draft.correction
      if(fit && !mix && (fit.tonal || fit.coefficients.length===504)) scene??=sampleScene(g,textures[0],w,h)
      const values=fit && !mix ? resolveResponse(fit.coefficients,scene,fit.prior) : undefined
      g.uniform1f(gain,values && fit ? fit.gain : 0)
      const limits=tonalLimits(fit?.tonal??0,scene)
      g.uniform1f(signalScale,limits[0])
      g.uniform1f(spill,limits[1])
      if(values) g.uniform3fv(coeff,values)
      if(!mix && !values) {
        g.activeTexture(g.TEXTURE2)
        g.texImage2D(g.TEXTURE_2D,0,g.RGBA,256,1,0,g.RGBA,g.UNSIGNED_BYTE,transferBytes(draft.tables))
      }
      g.uniform1f(weight,mix)
      g.drawArrays(g.TRIANGLES,0,3)
      if(g.getError()!==g.NO_ERROR){current=end=undefined;return false}
      return !g.isContextLost()
    },
    release(){
      textures.forEach(t=>g.deleteTexture(t))
      g.deleteProgram(program)
      current=end=undefined
    },
  }
}
