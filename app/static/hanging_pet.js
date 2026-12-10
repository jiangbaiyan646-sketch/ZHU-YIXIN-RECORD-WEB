(() => {
  const PRESS_DELAY_MS = 600;
  const DRAG_DISTANCE_PX = 8;
  const STRAIN_WINDOW_MS = 3000;

  function shouldOpenLongPress(durationMs, movedPx) {
    return durationMs >= PRESS_DELAY_MS && movedPx < DRAG_DISTANCE_PX;
  }

  function resolvePressAction({ durationMs, movedPx }) {
    if (movedPx >= DRAG_DISTANCE_PX) return "drag";
    return shouldOpenLongPress(durationMs, movedPx) ? "music" : "greeting";
  }

  function buildFrameSequence(state) {
    if (state === "greeting") {
      return ["greeting-01.png", "greeting-02.png", "greeting-03.png", "greeting-04.png", "greeting-03.png", "greeting-02.png", "greeting-05.png"];
    }
    if (state === "dizzy") {
      return ["dizzy-01.png", "dizzy-02.png", "dizzy-01.png", "dizzy-02.png", "dizzy-01.png", "dizzy-02.png"];
    }
    return ["idle.png"];
  }

  function classifyRelease({ extensionRatio, velocityY }) {
    if (extensionRatio >= 1.4 || velocityY >= 0.8) return "hard";
    if (extensionRatio >= 1.2 || velocityY >= 0.45) return "medium";
    return "gentle";
  }

  function shouldDizzy(events, now) {
    const recent = events.filter((event) => now - event.at <= STRAIN_WINDOW_MS);
    return recent.some((event) => event.kind === "hard") || recent.filter((event) => event.kind === "medium").length >= 4;
  }

  function computeRopePath(anchor, bob) {
    const middleX = (anchor.x + bob.x) / 2;
    const middleY = (anchor.y + bob.y) / 2;
    const sag = Math.min(34, Math.abs(bob.y - anchor.y) * 0.18 + Math.abs(bob.x - anchor.x) * 0.12);
    return `M${anchor.x} ${anchor.y} Q${middleX} ${middleY + sag} ${bob.x} ${bob.y}`;
  }

  function resolvePetTilt(displacementX) {
    return -displacementX * 0.16;
  }

  function getPetLayout({ widgetWidth, buttonTop, imageHeight, attachmentRatio, cardRight, displacementX = 0, displacementY = 0 }) {
    const attachmentY = buttonTop + imageHeight * attachmentRatio;
    return {
      left: cardRight - widgetWidth,
      anchor: { x: widgetWidth / 2, y: 0 },
      bob: { x: widgetWidth / 2 + displacementX, y: attachmentY + displacementY },
    };
  }

  function stepSpring(state, dt) {
    const safeDt = Math.min(Math.max(dt, 0), 0.04);
    const stiffness = 150;
    const damping = 18;
    const acceleration = (state.target - state.position) * stiffness - state.velocity * damping;
    const velocity = state.velocity + acceleration * safeDt;
    return { ...state, position: state.position + velocity * safeDt, velocity };
  }

  function createPlaylistPlayer(audio, tracks, random = Math.random, onChange = () => {}) {
    let queue = [];
    let currentTrack = "";
    let playing = false;
    let message = "点一下随机播放音乐";

    function publish() {
      onChange({ playing, message, currentTrack });
    }

    function refillQueue() {
      queue = [...tracks];
      for (let index = queue.length - 1; index > 0; index -= 1) {
        const swapIndex = Math.floor(random() * (index + 1));
        [queue[index], queue[swapIndex]] = [queue[swapIndex], queue[index]];
      }
      if (queue.length > 1 && queue[0] === currentTrack) [queue[0], queue[1]] = [queue[1], queue[0]];
    }

    async function playRandom() {
      if (!tracks.length) {
        message = "还没有歌曲";
        publish();
        return false;
      }
      if (!queue.length) refillQueue();
      currentTrack = queue.shift();
      audio.src = currentTrack;
      try {
        await audio.play();
        playing = true;
        message = "正在播放随机音乐";
        publish();
        return true;
      } catch (_) {
        playing = false;
        message = "播放失败，请再试一次";
        publish();
        return false;
      }
    }

    function pause() {
      audio.pause();
      playing = false;
      message = "音乐已暂停";
      publish();
    }

    async function handleEnded() {
      playing = false;
      return playRandom();
    }

    return { playRandom, pause, handleEnded, getState: () => ({ playing, message, currentTrack }) };
  }

  const exposed = { shouldOpenLongPress, resolvePressAction, buildFrameSequence, classifyRelease, shouldDizzy, createPlaylistPlayer, computeRopePath, resolvePetTilt, getPetLayout, stepSpring };
  globalThis.HangingPet = exposed;

  if (typeof document === "undefined") return;

  const button = document.getElementById("hanging-pet-button");
  const petRoot = document.getElementById("hanging-pet");
  const image = document.getElementById("hanging-pet-image");
  const popover = document.getElementById("hanging-pet-popover");
  const audio = document.getElementById("hanging-pet-audio");
  const musicToggle = document.getElementById("hanging-pet-music-toggle");
  const musicStatus = document.getElementById("hanging-pet-music-status");
  const ropePath = document.getElementById("hanging-pet-rope-path");
  const rope = ropePath?.closest("svg");
  const messageCard = document.querySelector('.collection-card[href="/messages"]');
  if (!button || !petRoot || !image || !popover || !audio || !musicToggle || !musicStatus || !ropePath || !rope) return;

  const playlistPlayer = createPlaylistPlayer(audio, Array.isArray(window.HANGING_PET_PLAYLIST) ? window.HANGING_PET_PLAYLIST : [], Math.random, ({ playing, message }) => {
    musicStatus.textContent = message;
    musicToggle.textContent = playing ? "暂停音乐" : "随机播放音乐";
  });
  musicToggle.addEventListener("click", async () => {
    if (playlistPlayer.getState().playing) playlistPlayer.pause();
    else await playlistPlayer.playRandom();
  });
  audio.addEventListener("ended", () => { playlistPlayer.handleEnded(); });

  const state = {
    activePointerId: null,
    startX: 0,
    startY: 0,
    startAt: 0,
    movedPx: 0,
    dragX: 0,
    dragY: 0,
    lastY: 0,
    lastAt: 0,
    longPressTimer: null,
    frameTimer: null,
    dizzy: false,
    strainEvents: [],
  };
  const physics = { x: { position: 0, velocity: 0, target: 0 }, y: { position: 0, velocity: 0, target: 0 } };
  let lastFrameAt = performance.now();
  let animationToken = 0;
  const frameLoads = new Map();

  function imagePath(filename) {
    return `/static/pet/${filename}`;
  }

  function preloadFrame(filename) {
    if (!frameLoads.has(filename)) {
      const frame = new Image();
      frame.src = imagePath(filename);
      frameLoads.set(filename, { frame, ready: frame.decode().catch(() => null) });
    }
    return frameLoads.get(filename).ready;
  }

  for (const kind of ["greeting", "dizzy"]) {
    for (const filename of buildFrameSequence(kind)) preloadFrame(filename);
  }

  function clearLongPress() {
    if (state.longPressTimer !== null) window.clearTimeout(state.longPressTimer);
    state.longPressTimer = null;
  }

  function resetPosition() {
    physics.x.target = 0;
    physics.y.target = 0;
  }

  function syncPetLayout() {
    const widgetWidth = petRoot.clientWidth;
    const widgetHeight = petRoot.clientHeight;
    if (!widgetWidth || !widgetHeight) return;
    rope.setAttribute("viewBox", `0 0 ${widgetWidth} ${widgetHeight}`);
    if (!messageCard) return;
    const cardBounds = messageCard.getBoundingClientRect();
    const layout = getPetLayout({
      widgetWidth,
      buttonTop: button.offsetTop,
      imageHeight: button.offsetHeight,
      attachmentRatio: 0.14,
      cardRight: cardBounds.right,
    });
    petRoot.style.left = `${Math.max(8, layout.left)}px`;
  }

  function showPopover() {
    popover.hidden = false;
  }

  function hidePopover() {
    popover.hidden = true;
  }

  async function playAnimation(kind, onDone) {
    const token = ++animationToken;
    if (state.frameTimer !== null) window.clearInterval(state.frameTimer);
    state.frameTimer = null;
    const frames = buildFrameSequence(kind);
    await Promise.all(frames.map(preloadFrame));
    if (token !== animationToken) return;
    let index = 0;
    image.src = imagePath(frames[index]);
    state.frameTimer = window.setInterval(() => {
      if (token !== animationToken) return;
      index += 1;
      if (index >= frames.length) {
        window.clearInterval(state.frameTimer);
        state.frameTimer = null;
        image.src = imagePath("idle.png");
        onDone?.();
        return;
      }
      image.src = imagePath(frames[index]);
    }, kind === "dizzy" ? 320 : 300);
  }

  function triggerDizzy() {
    state.dizzy = true;
    hidePopover();
    playAnimation("dizzy", () => {
      window.setTimeout(() => { state.dizzy = false; }, 800);
    });
  }

  function finishPointer(event, cancelled = false) {
    if (event.pointerId !== state.activePointerId) return;
    clearLongPress();
    try { button.releasePointerCapture(event.pointerId); } catch (_) { /* pointer already released */ }
    state.activePointerId = null;

    if (cancelled) {
      resetPosition();
      return;
    }

    const action = resolvePressAction({ durationMs: performance.now() - state.startAt, movedPx: state.movedPx });
    if (action === "music") {
      showPopover();
      return;
    }
    if (action === "greeting") {
      if (!state.dizzy) playAnimation("greeting");
      return;
    }

    const now = performance.now();
    const elapsed = Math.max(1, now - state.lastAt);
    const velocityY = Math.max(0, (event.clientY - state.lastY) / elapsed);
    const extensionRatio = 1 + Math.max(0, state.dragY) / 132;
    const kind = classifyRelease({ extensionRatio, velocityY });
    if (kind !== "gentle") state.strainEvents.push({ kind, at: now });
    state.strainEvents = state.strainEvents.filter((strain) => now - strain.at <= STRAIN_WINDOW_MS);
    resetPosition();
    if (shouldDizzy(state.strainEvents, now)) triggerDizzy();
  }

  button.addEventListener("pointerdown", (event) => {
    if (state.dizzy || event.button > 0) return;
    event.preventDefault();
    state.activePointerId = event.pointerId;
    state.startX = event.clientX;
    state.startY = event.clientY;
    state.startAt = performance.now();
    state.lastY = event.clientY;
    state.lastAt = state.startAt;
    state.movedPx = 0;
    state.dragX = 0;
    state.dragY = 0;
    button.setPointerCapture(event.pointerId);
    clearLongPress();
    state.longPressTimer = window.setTimeout(() => {
      if (!state.dizzy && shouldOpenLongPress(performance.now() - state.startAt, state.movedPx)) showPopover();
    }, PRESS_DELAY_MS);
  });

  button.addEventListener("pointermove", (event) => {
    if (event.pointerId !== state.activePointerId) return;
    const deltaX = event.clientX - state.startX;
    const deltaY = event.clientY - state.startY;
    state.movedPx = Math.hypot(deltaX, deltaY);
    if (state.movedPx >= DRAG_DISTANCE_PX) clearLongPress();
    state.dragX = Math.max(-58, Math.min(58, deltaX));
    state.dragY = Math.max(0, Math.min(118, deltaY));
    state.lastY = event.clientY;
    state.lastAt = performance.now();
    physics.x.target = state.dragX;
    physics.y.target = state.dragY;
  });

  button.addEventListener("pointerup", (event) => finishPointer(event));
  button.addEventListener("pointercancel", (event) => finishPointer(event, true));
  document.addEventListener("pointerdown", (event) => {
    if (!popover.hidden && !popover.contains(event.target) && event.target !== button) hidePopover();
  });

  function renderFrame(now) {
    const dt = (now - lastFrameAt) / 1000;
    lastFrameAt = now;
    if (state.activePointerId === null) {
      physics.x.target = 0;
      physics.y.target = 0;
    }
    physics.x = stepSpring(physics.x, dt);
    physics.y = stepSpring(physics.y, dt);
    const x = physics.x.position;
    const y = physics.y.position;
    const layout = getPetLayout({
      widgetWidth: petRoot.clientWidth,
      buttonTop: button.offsetTop,
      imageHeight: button.offsetHeight,
      attachmentRatio: 0.14,
      cardRight: 0,
      displacementX: x,
      displacementY: y,
    });
    button.style.transform = `translate(${x}px, ${y}px) rotate(${resolvePetTilt(x)}deg)`;
    ropePath.setAttribute("d", computeRopePath(layout.anchor, layout.bob));
    window.requestAnimationFrame(renderFrame);
  }
  window.addEventListener("resize", syncPetLayout);
  image.addEventListener("load", syncPetLayout);
  syncPetLayout();
  window.requestAnimationFrame(renderFrame);

})();
