import * as THREE from 'three';
import { CATALOG, previewModel } from './catalog.mts';
import { createCupParts } from './cup-geometry.mts';

const lang = document.documentElement.lang;
const words = lang.startsWith('pt') ? ['Ficha técnica', 'Altura', 'Boca', 'Base', 'Girar'] :
  lang === 'en' ? ['Specifications', 'Height', 'Rim', 'Base', 'Rotate'] :
  ['Ficha técnica', 'Altura', 'Boca', 'Base', 'Girar'];
const styles = {
  '9 oz': { brand: 'Nescafé Dolce Gusto', wrap: 'dolce', id: 'cup-9oz-double' },
  '12 oz': { brand: 'Shell Café', wrap: 'shell', id: 'cup-12oz-double' },
} as const;

function buildViewer(host: HTMLElement) {
  const renderer = new THREE.WebGLRenderer({ alpha: true, antialias: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  const scene = new THREE.Scene();
  const camera = new THREE.OrthographicCamera(-1, 1, 1, -1, .01, 12);
  const light = new THREE.DirectionalLight(0xfff5e7, 1.8);
  light.position.set(-2, 4, 4);
  scene.add(light, new THREE.HemisphereLight(0xffffff, 0xc5b7ab, 1.8));
  const paper = new THREE.MeshStandardMaterial({ color: 0xfff8e9, roughness: .92, side: THREE.DoubleSide });
  const exterior = new THREE.MeshStandardMaterial({ roughness: .94 });
  const textures = new Map<string, THREE.Texture>();
  let cup: ReturnType<typeof createCupParts> | undefined;
  const render = () => renderer.render(scene, camera);
  function resize() {
    if (!host.clientHeight || !host.clientWidth) return;
    const aspect = host.clientWidth / host.clientHeight;
    const half = Math.max(.84, .62 / aspect);
    camera.left = -half * aspect; camera.right = half * aspect;
    camera.top = half; camera.bottom = -half;
    camera.updateProjectionMatrix();
    renderer.setSize(host.clientWidth, host.clientHeight, false);
    render();
  }
  new ResizeObserver(resize).observe(host);
  host.append(renderer.domElement);
  function rotate(angle: number) { if (cup) { cup.group.rotation.y += angle; render(); } }
  let drag: { id: number; x: number } | undefined;
  host.onpointerdown = event => {
    if (!event.isPrimary || event.button !== 0) return;
    event.stopPropagation(); host.setPointerCapture(event.pointerId);
    drag = { id: event.pointerId, x: event.clientX };
  };
  host.onpointermove = event => {
    if (drag?.id !== event.pointerId) return;
    rotate((event.clientX - drag.x) * .012); drag.x = event.clientX;
  };
  host.onlostpointercapture = () => { drag = undefined; };
  host.onkeydown = event => {
    if (!['ArrowLeft','ArrowRight'].includes(event.key)) return;
    event.preventDefault(); event.stopPropagation(); rotate(event.key === 'ArrowLeft' ? -.22 : .22);
  };
  return function display(style: typeof styles[keyof typeof styles]) {
    const model = CATALOG.find(item => item.id === style.id)!;
    const shape = previewModel(model)!.shape;
    if (cup) { scene.remove(cup.group); cup.disposeGeometry(); }
    if (!textures.has(style.wrap)) textures.set(style.wrap, new THREE.TextureLoader().load('showroom/' + style.wrap + '-sleeve.webp', render));
    exterior.map = textures.get(style.wrap)!;
    exterior.map.colorSpace = THREE.SRGBColorSpace;
    exterior.needsUpdate = true;
    cup = createCupParts(shape, { exterior, paper, inside: paper, bottom: paper });
    cup.group.scale.setScalar(.90);
    cup.group.position.y = -model.heightMm / 200 * .9;
    scene.add(cup.group);
    camera.position.set(0, .83, 4);
    camera.lookAt(0,0,0);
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
    host.hidden = !visible;
    art.classList.toggle('has-turntable', visible);
    if (!visible || !style) { current = ''; return; }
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
      display ??= buildViewer(host);
      display(style);
    } catch {
      host.hidden = true; art.classList.remove('has-turntable');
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

