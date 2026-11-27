import * as THREE from 'three';
import { CATALOG } from './catalog.mts';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { HDRLoader } from 'three/addons/loaders/HDRLoader.js';
import { createCupMaterials, createCupRenderer } from './cup-rendering.mts';

const lang = document.documentElement.lang;
const words = lang.startsWith('pt') ? ['Ficha técnica', 'Altura', 'Boca', 'Base', 'Girar'] :
  lang === 'en' ? ['Specifications', 'Height', 'Rim', 'Base', 'Rotate'] :
  ['Ficha técnica', 'Altura', 'Boca', 'Base', 'Girar'];
const styles = {
  '9 oz': { brand: 'Nescafé Dolce Gusto', wrap: 'dolce', id: 'cup-9oz-double' },
  '12 oz': { brand: 'Shell Café', wrap: 'shell', id: 'cup-12oz-double' },
} as const;

type CupStyle = typeof styles[keyof typeof styles];

function groundShadow() {
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = 128;
  const ctx = canvas.getContext('2d')!;
  const falloff = ctx.createRadialGradient(64, 64, 0, 64, 64, 64);
  falloff.addColorStop(0, 'rgba(6, 5, 8, .63)');
  falloff.addColorStop(.32, 'rgba(6, 5, 8, .38)');
  falloff.addColorStop(.67, 'rgba(6, 5, 8, .09)');
  falloff.addColorStop(1, 'rgba(6, 5, 8, 0)');
  ctx.fillStyle = falloff;
  ctx.fillRect(0, 0, 128, 128);
  const map = new THREE.CanvasTexture(canvas);
  map.colorSpace = THREE.SRGBColorSpace;
  const material = new THREE.MeshBasicMaterial({ map, transparent: true, depthWrite: false, toneMapped: false });
  const shadow = new THREE.Mesh(new THREE.PlaneGeometry(1.72, 1.27), material);
  shadow.rotation.x = -Math.PI / 2;
  shadow.position.set(.11, -.55, -.1);
  return shadow;
}

function buildViewer(host: HTMLElement, onReady: (ready: boolean) => void) {
  const canvas = document.createElement('canvas');
  const renderer = createCupRenderer(canvas, true);
  renderer.toneMappingExposure = .91;
  const scene = new THREE.Scene();
  const environment = new HDRLoader().loadAsync('showroom/paper-studio.hdr').then(texture => {
    texture.mapping = THREE.EquirectangularReflectionMapping;
    scene.environment = texture;
  });
  scene.environmentIntensity = 1.15;
  const bounce = new THREE.HemisphereLight(0xfffaf0, 0xbdb6ac, .38);
  scene.add(bounce);
  const { cupMaterials, grain } = createCupMaterials(null);

  const printedPaper = new THREE.MeshPhysicalMaterial({
    color: '#ffffff', roughness: .58, bumpMap: grain, bumpScale: .00055,
    ior: 1.46, specularIntensity: .43, sheen: .23, sheenColor: new THREE.Color('#b9af9b'), sheenRoughness: .82,
  });
  const materials = { ...cupMaterials, exterior: printedPaper };
  for (const material of Object.values(materials)) material.vertexColors = true;
  cupMaterials.paper.color.set('#f7f6f1');
  cupMaterials.inside.color.set('#f3eee1');
  cupMaterials.bottom.color.set('#f3f0e7');
  const camera = new THREE.PerspectiveCamera(30, 1, .04, 15);
  const viewDirection = new THREE.Vector3(0, .33, 1).normalize();
  const shadow = groundShadow();
  scene.add(shadow);

  // Rotate the cup around its center in camera space, with no polar limits.
  // A quaternion keeps the axes responsive even after a full flip.
  const pivot = new THREE.Group();
  scene.add(pivot);
  const verticalAxis = new THREE.Vector3(0, 1, 0);
  const horizontalAxis = new THREE.Vector3(1, 0, 0);
  const rotation = new THREE.Quaternion();
  const textures = new Map<string, Promise<THREE.Texture>>();
  const models = new Map<string, Promise<THREE.Group>>();
  function loadModel(wrap: string) {
    let pending = models.get(wrap);
    if (!pending) {
      pending = new GLTFLoader().loadAsync('showroom/' + wrap + '-cycles.glb').then(gltf => {
        gltf.scene.traverse(object => {
          if (!(object instanceof THREE.Mesh)) return;
          const imported = object.material as THREE.MeshStandardMaterial;
          object.material = imported.name === 'Print' ? printedPaper :
            imported.name === 'Interior coating' ? cupMaterials.inside : cupMaterials.paper;
          // Blender's winding already points into the cavity.
          object.material.side = THREE.FrontSide;
          imported.dispose();
        });
        return gltf.scene;
      }).catch(error => { models.delete(wrap); throw error; });
      models.set(wrap, pending);
    }
    return pending;
  }
  let cup: THREE.Group | undefined;
  let currentRequest = 0;
  let contextLost = false;
  const localUp = new THREE.Vector3();
  const render = () => {
    if (contextLost || !host.clientHeight || !host.clientWidth) return;
    localUp.copy(verticalAxis).applyQuaternion(pivot.quaternion);
    const tilt = 1 - Math.abs(localUp.y);
    shadow.scale.set(1 + tilt * .13, 1 + tilt * .24, 1);
    shadow.material.opacity = 1 - tilt * .36;
    renderer.render(scene, camera);
  };

  function resize() {
    if (!host.clientHeight || !host.clientWidth) return;
    const aspect = host.clientWidth / host.clientHeight;
    const half = Math.max(.84, .62 / aspect);
    camera.aspect = aspect;
    camera.position.copy(viewDirection).multiplyScalar(half / Math.tan(THREE.MathUtils.degToRad(camera.fov / 2)));
    camera.lookAt(0, 0, 0);
    camera.updateProjectionMatrix();
    renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 2));
    renderer.setSize(host.clientWidth, host.clientHeight, false);
    render();
  }

  function rotate(horizontal: number, vertical: number) {
    pivot.quaternion.premultiply(rotation.setFromAxisAngle(verticalAxis, horizontal));
    pivot.quaternion.premultiply(rotation.setFromAxisAngle(horizontalAxis, vertical)).normalize();
    render();
  }

  let drag: { id: number; x: number; y: number } | undefined;
  host.addEventListener('pointerdown', event => {
    if (!event.isPrimary || event.button !== 0) return;
    event.stopPropagation();
    host.setPointerCapture(event.pointerId);
    drag = { id: event.pointerId, x: event.clientX, y: event.clientY };
  });
  host.addEventListener('pointermove', event => {
    if (drag?.id !== event.pointerId) return;
    const radiansPerPixel = 2 * Math.PI / Math.max(host.clientHeight, 220);
    rotate((event.clientX - drag.x) * radiansPerPixel, (event.clientY - drag.y) * radiansPerPixel);
    drag.x = event.clientX;
    drag.y = event.clientY;
  });
  host.addEventListener('lostpointercapture', () => { drag = undefined; });
  host.addEventListener('keydown', event => {
    switch (event.key) {
      case 'ArrowLeft': rotate(-.23, 0); break;
      case 'ArrowRight': rotate(.23, 0); break;
      case 'ArrowUp': rotate(0, -.23); break;
      case 'ArrowDown': rotate(0, .23); break;
      case 'Home': pivot.quaternion.identity(); render(); break;
      default: return;
    }
    event.preventDefault();
    event.stopPropagation();
  });
  host.addEventListener('dblclick', () => { pivot.quaternion.identity(); render(); });
  canvas.addEventListener('webglcontextlost', event => {
    event.preventDefault();
    contextLost = true;
    onReady(false);
  });
  canvas.addEventListener('webglcontextrestored', () => {
    contextLost = false;
    if (scene.environment) scene.environment.needsUpdate = true;
    grain.needsUpdate = true;
    if (printedPaper.map) printedPaper.map.needsUpdate = true;
    shadow.material.map!.needsUpdate = true;
    onReady(Boolean(cup));
    resize();
  });
  new ResizeObserver(resize).observe(host);
  host.append(canvas);

  function loadTexture(wrap: string) {
    let pending = textures.get(wrap);
    if (!pending) {
      pending = new THREE.TextureLoader().loadAsync('showroom/' + wrap + '-sleeve.webp').then(texture => {
        texture.flipY = false;
        texture.colorSpace = THREE.SRGBColorSpace;
        texture.anisotropy = Math.min(8, renderer.capabilities.getMaxAnisotropy());
        return texture;
      }).catch(error => { textures.delete(wrap); throw error; });
      textures.set(wrap, pending);
    }
    return pending;
  }

  return async function display(style: CupStyle | undefined) {
    const request = ++currentRequest;
    if (!style) return;
    const model = CATALOG.find(item => item.id === style.id)!;
    const [mesh, texture] = await Promise.all([loadModel(style.wrap), loadTexture(style.wrap), environment]);
    if (request !== currentRequest) return;
    if (cup) pivot.remove(cup);
    printedPaper.map = texture;
    printedPaper.needsUpdate = true;
    cup = mesh;
    cup.scale.setScalar(.9);
    cup.position.y = -model.heightMm / 200 * .9;
    shadow.position.y = cup.position.y - .048;
    pivot.quaternion.identity();
    pivot.add(cup);
    onReady(!contextLost);
    resize();
  };
}

function install(panel: HTMLElement) {
  const carousel = panel.closest<HTMLElement>('.showroom')!;
  const art = carousel.querySelector<HTMLElement>('.showroom-art')!;
  const wall = panel.querySelector<HTMLElement>('[data-cup-type]')!;
  const size = panel.querySelector<HTMLElement>('[data-cup-size]')!;
  const fields = panel.querySelector<HTMLElement>('.product-fields')!;
  const drawer = document.createElement('details');
  drawer.className = 'cup-spec-sheet';
  const summary = document.createElement('summary');
  const specs = document.createElement('dl');
  fields.before(drawer); drawer.append(summary, fields, specs);
  drawer.addEventListener('keydown', e => { if (e.key === 'Escape') { drawer.open = false; summary.focus(); } });
  const host = document.createElement('div');
  host.className = 'cup-turntable'; host.tabIndex = 0; host.hidden = true;
  host.setAttribute('role', 'group'); art.append(host);
  let display: ReturnType<typeof buildViewer> | undefined;
  let current = '';
  function showTurntable(ready: boolean) {
    const visible = ready && !panel.hidden && Boolean(current);
    host.hidden = !visible;
    art.classList.toggle('has-turntable', visible);
  }
  function update() {
    const selected = size.dataset.value as keyof typeof styles;
    const style = wall.dataset.value === 'doble' && styles[selected];
    const visible = Boolean(style && !panel.hidden);
    drawer.hidden = !style;
    // Keep the original selectors available for all catalogue variants.
    if (!style) {
      if (fields.parentElement === drawer) drawer.before(fields);
    } else if (fields.parentElement !== drawer) specs.before(fields);
    panel.classList.toggle('double-specs', Boolean(style));
    if (!visible || !style) {
      current = '';
      showTurntable(false);
      void display?.(undefined);
      return;
    }
    if (current === style.id) return;
    current = style.id;
    summary.textContent = words[0] + ' · ' + selected;
    host.setAttribute('aria-label', words[4] + ' · ' + style.brand + ' · ' + selected);
    const model = CATALOG.find(item => item.id === style.id)!;
    const formatter = new Intl.NumberFormat(lang);
    specs.replaceChildren();
    for (const [i,n] of [model.heightMm,model.rimOuterDiameterMm,model.footDiameterMm].entries()) {
      const dt = document.createElement('dt'), dd = document.createElement('dd');
      dt.textContent = words[i+1]; dd.textContent = formatter.format(n) + ' mm'; specs.append(dt, dd);
    }
    panel.dataset.brand = style.brand;
    try {
      display ??= buildViewer(host, showTurntable);
      void display(style).catch(() => { if (current === style.id) showTurntable(false); });
    } catch {
      showTurntable(false);
    }
  }
  panel.addEventListener('custom-select-change', () => queueMicrotask(update));
  new MutationObserver(update).observe(panel, { attributes:true, attributeFilter:['hidden'] });
  const startingSize = new URLSearchParams(location.search).get('vaso');
  if (startingSize === '9' || startingSize === '12') {
    wall.querySelector<HTMLButtonElement>('[data-value="doble"].custom-select-option')?.click();
    size.querySelector<HTMLButtonElement>('[data-value="' + startingSize + ' oz"].custom-select-option')?.click();
  }
  update();
}
const panel = document.querySelector<HTMLElement>('.showroom-panel:has([data-cup-type])');
if (panel) install(panel);

