import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import type { Artwork } from './artwork.mts';
import { CUP, DEFAULT_SURFACE, createSurfaceLayout, textureUV, type CupShape, type DesignState, type LayoutMode } from './layout.mts';
import { composePrint } from './print.mts';
import { createCupParts } from './cup-geometry.mts';
import { studioView } from './view.mts';
import { createCupRenderer, addCupLighting, createCupMaterials } from './cup-rendering.mts';

export type Paper = 'white' | 'kraft';
export interface Studio {
  setDimensions(shape: CupShape): void;
  update(artwork: Artwork | null, state: DesignState, paper: Paper): void;
  resetView(): void;
  showSide(back: boolean): void;
  rotate(horizontal: number, vertical?: number): void;
  capture(): Promise<Blob>;
  exportModel(name?: string): Promise<Blob>;
  exportVideo(onProgress?: (percent: number) => void): Promise<Blob>;
  dispose(): void;
}

function contactShadow(): THREE.Mesh {
  const canvas = document.createElement('canvas');
  canvas.width = 256; canvas.height = 256;
  const ctx = canvas.getContext('2d')!;
  const gradient = ctx.createRadialGradient(128, 128, 15, 128, 128, 125);
  gradient.addColorStop(0, 'rgba(43,37,26,0.31)');
  gradient.addColorStop(0.3, 'rgba(43,37,26,0.22)');
  gradient.addColorStop(0.6, 'rgba(43,37,26,0.07)');
  gradient.addColorStop(1, 'rgba(43,37,26,0)');
  ctx.fillStyle = gradient; ctx.fillRect(0, 0, 256, 256);
  const map = new THREE.CanvasTexture(canvas);
  map.colorSpace = THREE.SRGBColorSpace;
  const shadow = new THREE.Mesh(new THREE.PlaneGeometry(1.55, 1.35), new THREE.MeshBasicMaterial({ map, transparent: true, depthWrite: false, toneMapped: false }));
  shadow.rotation.x = -Math.PI / 2;
  shadow.position.set(0.04, 0.002, 0.04);
  return shadow;
}

export function createStudio(canvas: HTMLCanvasElement, onContext: (lost: boolean) => void): Studio {
  const renderer = createCupRenderer(canvas);
  const scene = new THREE.Scene();
  scene.background = new THREE.Color('#eeede8');
  scene.fog = new THREE.Fog('#eeede8', 6, 15);
  const camera = new THREE.PerspectiveCamera(31, 1, 0.05, 40);
  // The wheel belongs to the page/browser, never to the product camera.
  const pageWheel = (event: WheelEvent): void => {
    event.stopImmediatePropagation();
  };
  canvas.addEventListener('wheel', pageWheel, { capture: true, passive: true });
  const controls = new OrbitControls(camera, canvas);
  controls.target.set(0, 0.61, 0);
  controls.enablePan = false;
  controls.enableZoom = false;
  controls.touches.TWO = THREE.TOUCH.DOLLY_ROTATE;
  controls.enableDamping = !window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  controls.dampingFactor = 0.1;
  controls.rotateSpeed = 0.65;
  controls.minPolarAngle = 0.55;
  controls.maxPolarAngle = Math.PI / 2 + 0.09;

  const lighting = addCupLighting(scene, renderer);

  const floor = new THREE.Mesh(new THREE.PlaneGeometry(200, 200), new THREE.MeshStandardMaterial({ color: '#e5e2da', roughness: 1 }));
  floor.rotation.x = -Math.PI / 2; floor.receiveShadow = true;
  const shadow = contactShadow();
  scene.add(floor, shadow);

  let surface = DEFAULT_SURFACE;
  let mappedMode: LayoutMode = 'logo';

  const textureCanvas = document.createElement('canvas');
  textureCanvas.width = Math.min(window.innerWidth < 780 ? 1024 : 2048, renderer.capabilities.maxTextureSize);
  textureCanvas.height = Math.round(textureCanvas.width * surface.wrap.height / surface.wrap.width);
  const ctx = textureCanvas.getContext('2d')!;
  function makePrintTexture(): THREE.CanvasTexture {
    const texture = new THREE.CanvasTexture(textureCanvas);
    texture.colorSpace = THREE.SRGBColorSpace;
    texture.anisotropy = Math.min(8, renderer.capabilities.getMaxAnisotropy());
    return texture;
  }
  let printTexture = makePrintTexture();
  const { cupMaterials, grain } = createCupMaterials(printTexture);
  const { exterior: exteriorMaterial, paper: paperMaterial, bottom: bottomMaterial } = cupMaterials;
  let parts = createCupParts(CUP, cupMaterials);
  scene.add(parts.group);
  let bodyGeometry = parts.exterior.geometry;
  let uv = bodyGeometry.getAttribute('uv');
  let nativeUV = Float32Array.from(uv.array);
  for (let i = 0; i < uv.count; i++) {
    const [u, v] = textureUV(nativeUV[i * 2], nativeUV[i * 2 + 1], 'logo');
    uv.setXY(i, u, v);
  }

  let frame = 0;
  let disposed = false;
  let contextLost = false;
  let exportInProgress = false;
  let mobileLayout: boolean | null = null;
  function defaultCamera(): void {
    const view = studioView(Boolean(mobileLayout));
    controls.target.set(...view.target);
    camera.position.set(...view.position);
    controls.update(); controls.saveState();
  }
  function setDimensions(shape: CupShape): void {
    if (JSON.stringify(shape) === JSON.stringify(surface.cup)) return;
    const nextSurface = createSurfaceLayout(shape);
    const nextParts = createCupParts(shape, cupMaterials);
    scene.remove(parts.group); parts.disposeGeometry();
    parts = nextParts; scene.add(parts.group);
    bodyGeometry = parts.exterior.geometry;
    uv = bodyGeometry.getAttribute('uv'); nativeUV = Float32Array.from(uv.array);
    surface = nextSurface;
    for (let i = 0; i < uv.count; i++) {
      const [u, v] = textureUV(nativeUV[i * 2], nativeUV[i * 2 + 1], mappedMode, surface);
      uv.setXY(i, u, v);
    }
    uv.needsUpdate = true;
    const foot = shape.details?.foot ?? shape.bottom;
    shadow.scale.set(foot / CUP.bottom, foot / CUP.bottom, 1);
    // Geometry changes in physical units; the camera and viewing angle stay put.
    controls.update(); invalidate();
  }
  function invalidate(): void {
    if (!frame && !disposed && !contextLost && !document.hidden && !exportInProgress) frame = requestAnimationFrame(render);
  }
  function render(): void {
    frame = 0;
    if (disposed || contextLost) return;
    controls.update();
    renderer.render(scene, camera);
  }
  function resize(): void {
    if (exportInProgress) return;
    const { width, height } = canvas.getBoundingClientRect();
    if (width < 1 || height < 1) return;
    const mobile = window.innerWidth < 780;
    if (mobile !== mobileLayout) {
      mobileLayout = mobile;
      defaultCamera();
    }
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, mobile ? 1.5 : 1.75));
    renderer.setSize(width, height, false);
    camera.aspect = width / height;
    camera.setViewOffset(width, height, mobile ? 0 : -width * 0.1, -height * (mobile ? 0.12 : 0.03), width, height);
    camera.updateProjectionMatrix();
    invalidate();
  }
  const observer = new ResizeObserver(resize);
  observer.observe(canvas);
  controls.addEventListener('change', invalidate);
  const visibility = () => { if (document.hidden) { cancelAnimationFrame(frame); frame = 0; } else { resize(); invalidate(); } };
  const lost = (event: Event) => { event.preventDefault(); contextLost = true; cancelAnimationFrame(frame); frame = 0; onContext(true); };
  const restored = () => {
    contextLost = false;
    // Render targets have no CPU pixel source and must be regenerated after loss.
    lighting.refreshEnvironment();
    printTexture.needsUpdate = true; grain.needsUpdate = true;
    onContext(false); resize(); invalidate();
  };
  canvas.addEventListener('webglcontextlost', lost);
  canvas.addEventListener('webglcontextrestored', restored);
  document.addEventListener('visibilitychange', visibility);
  window.addEventListener('resize', resize);
  resize();

  return {
    setDimensions,
    update(artwork, state, paper) {
      if (mappedMode !== state.mode) {
        for (let i = 0; i < uv.count; i++) {
          const [u, v] = textureUV(nativeUV[i * 2], nativeUV[i * 2 + 1], state.mode, surface);
          uv.setXY(i, u, v);
        }
        uv.needsUpdate = true;
        mappedMode = state.mode;
      }
      const color = paper === 'white' ? '#f5f1e7' : '#b68d60';
      paperMaterial.color.set(color);
      bottomMaterial.color.set(paper === 'white' ? '#ddd7c9' : '#a57f53');
      const ratio = surface.wrap.height / surface.wrap.width;
      const textureHeight = Math.round(textureCanvas.width * ratio);
      if (textureCanvas.height !== textureHeight) {
        // Texture dimensions are immutable after GPU upload in Three.js.
        // Recreate the resource instead of leaving an old-sized GPU image.
        printTexture.dispose();
        textureCanvas.height = textureHeight;
        printTexture = makePrintTexture();
        exteriorMaterial.map = printTexture;
      }
      composePrint(ctx, artwork, state, paper, surface);
      printTexture.needsUpdate = true;
      invalidate();
    },
    resetView() { if (!exportInProgress) { controls.reset(); invalidate(); } },
    showSide(back) {
      if (exportInProgress) return;
      // Reset first to clear any damping left from a drag, then choose a known
      // front/back angle. Loading a new image always returns to its front.
      controls.reset();
      if (back) {
        const offset = camera.position.clone().sub(controls.target);
        offset.applyAxisAngle(new THREE.Vector3(0, 1, 0), Math.PI);
        camera.position.copy(controls.target).add(offset);
        controls.update();
      }
      invalidate();
    },
    rotate(horizontal, vertical = 0) {
      if (exportInProgress) return;
      const offset = camera.position.clone().sub(controls.target);
      const spherical = new THREE.Spherical().setFromVector3(offset);
      spherical.theta += horizontal;
      spherical.phi = THREE.MathUtils.clamp(spherical.phi + vertical, controls.minPolarAngle, controls.maxPolarAngle);
      camera.position.copy(controls.target).add(new THREE.Vector3().setFromSpherical(spherical));
      controls.update(); invalidate();
    },
    async capture() {
      if (contextLost || disposed) throw new Error('El visor no está disponible. Esperá a que se recupere o volvé a cargar la página.');
      if (exportInProgress) throw new Error('Ya hay una descarga en preparación.');
      exportInProgress = true;
      const size = renderer.getSize(new THREE.Vector2());
      const ratio = renderer.getPixelRatio();
      const oldAspect = camera.aspect;
      const output = document.createElement('canvas');
      try {
        cancelAnimationFrame(frame); frame = 0;
        const width = window.innerWidth < 780 ? 1200 : 1600;
        const height = Math.round(width / oldAspect);
        renderer.setPixelRatio(1);
        renderer.setSize(width, height, false);
        renderer.render(scene, camera);
        output.width = width; output.height = height;
        const outputContext = output.getContext('2d');
        if (!outputContext) throw new Error('No se pudo preparar la captura.');
        // Copy immediately while WebGL's drawing buffer is still valid.
        outputContext.drawImage(canvas, 0, 0);
        const blob = await new Promise<Blob>((resolve, reject) => output.toBlob((value) => value ? resolve(value) : reject(new Error('No se pudo generar el PNG.')), 'image/png'));
        return blob;
      } finally {
        output.width = 0; output.height = 0;
        renderer.setPixelRatio(ratio); renderer.setSize(size.x, size.y, false);
        camera.aspect = oldAspect; camera.updateProjectionMatrix();
        exportInProgress = false; resize(); invalidate();
      }
    },
    async exportModel(name = 'NIUPACK') {
      if (contextLost || disposed) throw new Error('El visor no está disponible. Esperá a que se recupere o volvé a cargar la página.');
      if (exportInProgress) throw new Error('Ya hay una descarga en preparación.');
      exportInProgress = true;
      try {
        const { exportCupModel } = await import('./model-export.mts');
        return await exportCupModel(parts.group, name);
      } finally {
        exportInProgress = false; invalidate();
      }
    },
    async exportVideo(onProgress = () => {}) {
      if (contextLost || disposed) throw new Error('El visor no está disponible. Esperá a que se recupere o volvé a cargar la página.');
      if (exportInProgress) throw new Error('Ya hay una descarga en preparación.');
      exportInProgress = true;
      controls.enabled = false;
      cancelAnimationFrame(frame); frame = 0;
      const size = renderer.getSize(new THREE.Vector2());
      const ratio = renderer.getPixelRatio();
      const rotation = parts.group.quaternion.clone();
      const output = document.createElement('canvas');
      try {
        const { VIDEO, exportTurntable } = await import('./video-export.mts');
        output.width = VIDEO.width; output.height = VIDEO.height;
        const context = output.getContext('2d', { alpha: false });
        if (!context) throw new Error('No se pudo generar el video. Intentá de nuevo.');
        const bounds = new THREE.Box3().setFromObject(parts.group);
        const center = bounds.getCenter(new THREE.Vector3());
        const dimensions = bounds.getSize(new THREE.Vector3());
        const videoCamera = new THREE.PerspectiveCamera(31, VIDEO.width / VIDEO.height, 0.05, 40);
        const tangent = Math.tan(THREE.MathUtils.degToRad(videoCamera.fov / 2));
        const distance = Math.max(dimensions.y / (2 * tangent), Math.max(dimensions.x, dimensions.z) / (2 * tangent * videoCamera.aspect)) * 1.35;
        videoCamera.position.copy(center).add(new THREE.Vector3(0, distance * 0.18, distance));
        videoCamera.lookAt(center);
        renderer.setPixelRatio(1); renderer.setSize(VIDEO.width, VIDEO.height, false);
        return await exportTurntable({
          canvas: output, onProgress,
          checkActive() {
            if (contextLost || disposed) throw new Error('El visor no está disponible. Esperá a que se recupere o volvé a cargar la página.');
            if (document.hidden) throw new Error('Mantené esta pestaña abierta mientras se prepara el video. Volvé a intentarlo.');
          },
          draw(turn) {
            parts.group.quaternion.copy(rotation);
            parts.group.rotateY(turn * Math.PI * 2);
            renderer.render(scene, videoCamera);
            context.drawImage(canvas, 0, 0);
          },
        });
      } finally {
        output.width = 0; output.height = 0;
        output.remove();
        parts.group.quaternion.copy(rotation);
        if (!disposed) {
          renderer.setPixelRatio(ratio); renderer.setSize(size.x, size.y, false);
          controls.enabled = true;
        }
        exportInProgress = false;
        if (!disposed) { resize(); invalidate(); }
      }
    },
    dispose() {
      disposed = true; cancelAnimationFrame(frame);
      observer.disconnect(); controls.dispose();
      canvas.removeEventListener('wheel', pageWheel, true);
      canvas.removeEventListener('webglcontextlost', lost);
      canvas.removeEventListener('webglcontextrestored', restored);
      document.removeEventListener('visibilitychange', visibility);
      window.removeEventListener('resize', resize);
      scene.traverse((object) => {
        if (object instanceof THREE.Mesh) {
          object.geometry.dispose();
          const materials = Array.isArray(object.material) ? object.material : [object.material];
          for (const material of materials) {
            if (material instanceof THREE.MeshBasicMaterial && material.map && material.map !== printTexture) material.map.dispose();
            material.dispose();
          }
        }
      });
      printTexture.dispose(); grain.dispose(); lighting.dispose(); renderer.dispose();
      textureCanvas.width = 0; textureCanvas.height = 0;
    },
  };
}
