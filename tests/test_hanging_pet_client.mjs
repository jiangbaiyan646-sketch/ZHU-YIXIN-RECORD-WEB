import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";

const source = fs.readFileSync(new URL("../app/static/hanging_pet.js", import.meta.url), "utf8");
vm.runInThisContext(source, { filename: "hanging_pet.js" });

const pet = globalThis.HangingPet;

assert.equal(pet.shouldOpenLongPress(600, 0), true, "a stationary 600ms press opens music");
assert.equal(pet.shouldOpenLongPress(599, 0), false, "a shorter press stays a click");
assert.equal(pet.shouldOpenLongPress(800, 9), false, "a moved press becomes a drag, not a long press");
assert.equal(pet.resolvePressAction({ durationMs: 600, movedPx: 0 }), "music", "long press opens music without also greeting");
assert.equal(pet.resolvePressAction({ durationMs: 100, movedPx: 0 }), "greeting", "short stationary press greets");
assert.equal(pet.resolvePressAction({ durationMs: 700, movedPx: 9 }), "drag", "moved press stays a drag");

assert.deepEqual(pet.buildFrameSequence("greeting"), [
  "greeting-01.png",
  "greeting-02.png",
  "greeting-03.png",
  "greeting-04.png",
  "greeting-03.png",
  "greeting-02.png",
  "greeting-05.png",
]);
assert.deepEqual(pet.buildFrameSequence("dizzy"), [
  "dizzy-01.png", "dizzy-02.png", "dizzy-01.png", "dizzy-02.png", "dizzy-01.png", "dizzy-02.png",
]);

assert.equal(pet.classifyRelease({ extensionRatio: 1.18, velocityY: 0.1 }), "gentle");
assert.equal(pet.classifyRelease({ extensionRatio: 1.28, velocityY: 0.2 }), "medium");
assert.equal(pet.classifyRelease({ extensionRatio: 1.48, velocityY: 0.2 }), "hard", "one deliberate downward pull causes dizziness");

assert.equal(pet.shouldDizzy([{ kind: "hard", at: 1000 }], 1001), true, "one hard pull causes dizziness");
assert.equal(pet.shouldDizzy([
  { kind: "medium", at: 100 },
  { kind: "medium", at: 700 },
  { kind: "medium", at: 1300 },
  { kind: "medium", at: 1900 },
], 2000), true, "four medium pulls within three seconds cause dizziness");
assert.equal(pet.shouldDizzy([
  { kind: "medium", at: 100 },
  { kind: "medium", at: 700 },
  { kind: "medium", at: 1300 },
], 2000), false, "small or infrequent pulls do not cause dizziness");

function makeAudio() {
  return {
    src: "",
    paused: true,
    playCalls: 0,
    play() { this.paused = false; this.playCalls += 1; return Promise.resolve(); },
    pause() { this.paused = true; },
  };
}

const emptyAudio = makeAudio();
const emptyPlayer = pet.createPlaylistPlayer(emptyAudio, [], () => 0);
assert.equal(await emptyPlayer.playRandom(), false, "an empty playlist does not start audio");
assert.equal(emptyAudio.playCalls, 0);
assert.equal(emptyPlayer.getState().message, "还没有歌曲");

const audio = makeAudio();
const player = pet.createPlaylistPlayer(audio, ["/static/pet/music/a.mp3", "/static/pet/music/b.mp3"], () => 0);
assert.equal(player.getState().playing, false, "a fresh page starts silent");
await player.playRandom();
assert.equal(audio.playCalls, 1, "only the explicit player action starts audio");
const firstTrack = audio.src;
await player.handleEnded();
assert.equal(audio.playCalls, 2, "ending a song advances automatically");
assert.notEqual(audio.src, firstTrack, "the next song does not immediately repeat");
player.pause();
assert.equal(player.getState().playing, false, "pause clears active playback state");

const oneTrackAudio = makeAudio();
const oneTrackPlayer = pet.createPlaylistPlayer(oneTrackAudio, ["/static/pet/music/only.mp3"], () => 0);
await oneTrackPlayer.playRandom();
await oneTrackPlayer.handleEnded();
assert.equal(oneTrackAudio.playCalls, 2, "a one-song playlist loops safely after it ends");

const straightRope = pet.computeRopePath({ x: 80, y: 0 }, { x: 80, y: 108 });
const pulledRope = pet.computeRopePath({ x: 80, y: 0 }, { x: 126, y: 190 });
assert.notEqual(pulledRope, straightRope, "rope path follows the moved pet");
assert.match(pulledRope, /126 190$/, "rope ends at the pet attachment point");

const layout = pet.getPetLayout({
  widgetWidth: 184,
  buttonTop: 142,
  imageHeight: 208,
  attachmentRatio: 0.14,
  cardRight: 600,
  displacementX: -30,
  displacementY: 45,
});
assert.equal(layout.left, 416, "the pet's right edge aligns with the pocket-message card");
assert.deepEqual(layout.anchor, { x: 92, y: 0 }, "rope starts from the center of the widget");
assert.equal(layout.bob.x, 62, "rope end follows a leftward pull");
assert.equal(layout.bob.y, 216.12, "rope end lands on the visible braid attachment point");
assert.equal(pet.resolvePetTilt(-30), 4.8, "a leftward pull points the feet outward to the left");
assert.equal(pet.resolvePetTilt(30), -4.8, "a rightward pull points the feet outward to the right");

let spring = { position: 80, velocity: 0, target: 0 };
for (let step = 0; step < 180; step += 1) spring = pet.stepSpring(spring, 1 / 60);
assert.ok(Math.abs(spring.position) < 1, "released pet settles at its hanging position");
assert.ok(Math.abs(spring.velocity) < 2, "released pet eventually stops moving");

console.log("hanging pet gesture behavior passed");
