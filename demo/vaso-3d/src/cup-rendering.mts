import * as THREE from 'three';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';

function noiseTexture(): THREE.CanvasTexture {
  const canvas = document.createElement('canvas');
  canvas.width = 256; canvas.height = 256;
  const ctx = canvas.getContext('2d')!;
  const image = ctx.createImageData(256, 256);
  let seed = 712;
  for (let i = 0; i < image.data.length; i += 4) {
    seed = (1664525 * seed + 1013904223) >>> 0;
    const value = 110 + (seed % 40);
    image.data[i] = value; image.data[i + 1] = value; image.data[i + 2] = value; image.data[i + 3] = 255;
  }
  ctx.putImageData(image, 0, 0);
  const texture = new THREE.CanvasTexture(canvas);
  texture.wrapS = texture.wrapT = THREE.RepeatWrapping;
  texture.repeat.set(9, 5);
  return texture;
}

export function createCupRenderer(canvas: HTMLCanvasElement, alpha = false) {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha, powerPreference: 'default', preserveDrawingBuffer: false });
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.NeutralToneMapping;
  renderer.toneMappingExposure = 1;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFShadowMap;
  return renderer;
}

export function addCupLighting(scene: THREE.Scene, renderer: THREE.WebGLRenderer, showroom = false) {
  function makeEnvironment() {
    const environment = new RoomEnvironment();
    const pmrem = new THREE.PMREMGenerator(renderer);
    const result = pmrem.fromScene(environment, 0.04);
    environment.dispose(); pmrem.dispose();
    return result;
  }
  function refreshEnvironment() {
    const next = makeEnvironment();
    environment?.dispose();
    environment = next;
    scene.environment = environment.texture;
  }
  let environment: THREE.WebGLRenderTarget | undefined;
  refreshEnvironment();
  scene.environmentIntensity = showroom ? .47 : .32;
  scene.add(new THREE.HemisphereLight('#ffffff', '#9d9483', showroom ? .56 : 1.45));
  const key = new THREE.DirectionalLight('#fff8ed', showroom ? 2.45 : 2.5);
  key.position.set(showroom ? -4.0 : -2.8, 4.5, showroom ? 1.65 : 3.2);
  key.castShadow = true;
  key.shadow.mapSize.set(1024, 1024);
  key.shadow.camera.left = -2.3; key.shadow.camera.right = 2.3;
  key.shadow.camera.top = 2.3; key.shadow.camera.bottom = -2.3;
  key.shadow.camera.near = 0.5; key.shadow.camera.far = 12;
  key.shadow.normalBias = 0.018; key.shadow.bias = -0.0002;
  key.shadow.radius = 6;
  scene.add(key);
  const fill = new THREE.DirectionalLight('#f4f7ff', .65);
  fill.position.set(3, 2, -1.4); scene.add(fill);
  return {
    refreshEnvironment,
    dispose() { environment?.dispose(); key.shadow.dispose(); },
  };
}

export function createCupMaterials(printTexture: THREE.Texture | null) {
  const grain = noiseTexture();
  const exteriorMaterial = new THREE.MeshStandardMaterial({ color: '#ffffff', map: printTexture, bumpMap: grain, bumpScale: 0.0012, roughness: 0.87, metalness: 0 });
  const insideMaterial = new THREE.MeshStandardMaterial({ color: '#eee9dd', roughness: 0.78, side: THREE.BackSide, bumpMap: grain, bumpScale: 0.0006 });
  const paperMaterial = new THREE.MeshStandardMaterial({ color: '#f5f1e7', roughness: 0.84, bumpMap: grain, bumpScale: 0.0009 });
  const bottomMaterial = new THREE.MeshStandardMaterial({ color: '#ded8c9', roughness: 0.88 });
  const cupMaterials = { exterior: exteriorMaterial, inside: insideMaterial, paper: paperMaterial, bottom: bottomMaterial };
  return { cupMaterials, grain };
}
