// View tools: section plane, two-point measurement and motion playback.
export function initTools({ THREE, renderer, scene, camera, controls, model, canvas, render }) {
  const $ = (id) => document.getElementById(id);
  const plane = new THREE.Plane();
  const marks = new THREE.Group();
  scene.add(marks);
  let points = [];
  let playing = 0;

  function section() {
    const axis = $('section-axis').value;
    $('section-at').disabled = !axis;
    if (!axis || !model.children.length) {
      renderer.clippingPlanes = [];
    } else {
      const box = new THREE.Box3().setFromObject(model);
      const at = box.min[axis] + (box.max[axis] - box.min[axis]) * $('section-at').value / 1000;
      plane.normal.set(0, 0, 0)[`set${axis.toUpperCase()}`](-1);
      plane.constant = at;
      renderer.clippingPlanes = [plane];
      $('readout').textContent = `断面 ${axis.toUpperCase()} = ${at.toFixed(1)} mm`;
    }
    for (const mesh of model.children) mesh.material.side = axis ? THREE.DoubleSide : THREE.FrontSide;
    render();
  }

  function clearMarks() {
    for (const child of [...marks.children]) { child.geometry.dispose(); child.material.dispose(); marks.remove(child); }
    points = [];
  }

  function pick(event) {
    const box = canvas.getBoundingClientRect();
    const ray = new THREE.Raycaster();
    ray.setFromCamera({ x: ((event.clientX - box.left) / box.width) * 2 - 1, y: -((event.clientY - box.top) / box.height) * 2 + 1 }, camera);
    const hit = ray.intersectObjects(model.children.filter((m) => m.visible))
      .find((h) => !renderer.clippingPlanes.length || plane.distanceToPoint(h.point) >= 0);
    if (!hit) return;
    // snap to a corner of the face when the click is close to one
    const position = hit.object.geometry.attributes.position;
    const near = [hit.face.a, hit.face.b, hit.face.c]
      .map((i) => new THREE.Vector3().fromBufferAttribute(position, i).applyMatrix4(hit.object.matrixWorld))
      .sort((a, b) => a.distanceTo(hit.point) - b.distanceTo(hit.point))[0];
    const point = near.distanceTo(hit.point) < 1.0 ? near : hit.point.clone();
    if (points.length === 2) clearMarks();
    points.push(point);
    const dot = new THREE.Mesh(new THREE.SphereGeometry(0.9, 8, 6), new THREE.MeshBasicMaterial({ color: 0xd1242f, depthTest: false }));
    dot.position.copy(point);
    marks.add(dot);
    if (points.length === 2) {
      marks.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(points), new THREE.LineBasicMaterial({ color: 0xd1242f, depthTest: false })));
      const d = new THREE.Vector3().subVectors(points[1], points[0]);
      $('readout').textContent = `距離 ${d.length().toFixed(2)} mm (X ${Math.abs(d.x).toFixed(2)} / Y ${Math.abs(d.y).toFixed(2)} / Z ${Math.abs(d.z).toFixed(2)})`;
    } else {
      $('readout').textContent = '2点目をクリック';
    }
    render();
  }

  function pose(t) {
    const turn = new THREE.Quaternion();
    for (const mesh of model.children) {
      const motion = mesh.userData.motion;
      if (!motion) continue;
      mesh.quaternion.identity();
      mesh.position.set(0, 0, 0);
      // a part may move in steps, each in its own share of the cycle (close, then raise)
      for (const step of motion.steps ?? [motion]) {
        const [from, to] = step.window ?? [0, 1];
        const u = Math.min(1, Math.max(0, (t - from) / (to - from)));
        if (step.slide) {
          mesh.position.addScaledVector(new THREE.Vector3().fromArray(step.slide), u);
          continue;
        }
        const spec = step.turn ?? step.orbit;
        const angle = spec.from + (spec.to - spec.from) * u;
        turn.setFromAxisAngle(new THREE.Vector3().fromArray(spec.axis), angle);
        if (step.turn) {
          const centre = new THREE.Vector3().fromArray(spec.centre);
          mesh.quaternion.premultiply(turn);
          mesh.position.add(centre.clone().sub(centre.clone().applyQuaternion(turn)));
        } else {
          const arm = new THREE.Vector3().fromArray(spec.arm);
          mesh.position.add(arm.clone().applyQuaternion(turn).sub(arm));
        }
      }
      mesh.updateMatrixWorld();
    }
  }

  // each part moves back along the path it was assembled on
  function explode() {
    const t = Number($('explode').value) / 100;
    for (const mesh of model.children) {
      mesh.position.fromArray(mesh.userData.explode ?? [0, 0, 0]).multiplyScalar(t);
      mesh.quaternion.identity();
      mesh.updateMatrixWorld();
    }
    render();
  }

  function stop() {
    cancelAnimationFrame(playing);
    playing = 0;
    $('play').textContent = '▶ 動作';
    explode();
  }

  $('play').onclick = () => {
    if (playing) return stop();
    $('explode').value = 0;
    explode();
    const started = performance.now();
    const step = (now) => {
      pose((1 - Math.cos((now - started) / 1200 * Math.PI)) / 2);
      renderer.render(scene, camera);
      playing = requestAnimationFrame(step);
    };
    playing = requestAnimationFrame(step);
    $('play').textContent = '■ 停止';
  };
  $('explode').oninput = () => { if (playing) { stop(); } clearMarks(); explode(); };
  $('section-axis').onchange = section;
  $('section-at').oninput = section;
  $('measure').onclick = () => {
    const on = $('measure').getAttribute('aria-pressed') !== 'true';
    $('measure').setAttribute('aria-pressed', String(on));
    clearMarks();
    $('readout').textContent = on ? '1点目をクリック' : '';
    render();
  };
  // a click that did not drag the view is a pick
  let down = null;
  canvas.addEventListener('pointerdown', (e) => { down = [e.clientX, e.clientY]; });
  canvas.addEventListener('pointerup', (e) => {
    if ($('measure').getAttribute('aria-pressed') === 'true' && down && e.button === 0 && Math.hypot(e.clientX - down[0], e.clientY - down[1]) < 4) pick(e);
  });

  return {
    shown() {                                   // a new model is on screen
      $('explode').value = 0;
      stop();
      clearMarks();
      $('readout').textContent = '';
      $('play').disabled = !model.children.some((m) => m.userData.motion);
      section();
    },
  };
}
