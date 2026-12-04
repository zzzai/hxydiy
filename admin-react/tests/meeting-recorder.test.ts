import assert from 'node:assert/strict';
import test from 'node:test';
import { WavRecorder, wavBlob } from '../src/technician/wavRecorder.ts';

test('WAV header sizes, rate and PCM payload match the stored samples', async () => {
  const raw = new Uint8Array([1,0,255,127]);
  const bytes = Buffer.from(await wavBlob([raw], 2).arrayBuffer());
  assert.equal(bytes.toString('ascii',0,4),'RIFF');
  assert.equal(bytes.readUInt32LE(4),40);
  assert.equal(bytes.toString('ascii',8,12),'WAVE');
  assert.equal(bytes.readUInt16LE(20),1);
  assert.equal(bytes.readUInt16LE(22),1);
  assert.equal(bytes.readUInt32LE(24),16000);
  assert.equal(bytes.readUInt16LE(34),16);
  assert.equal(bytes.readUInt32LE(40),4);
  assert.deepEqual(bytes.subarray(44),Buffer.from(raw));
});

test('44.1k input checkpoints after 5 actual seconds and leaves no fabricated sample at stop', async () => {
  let callback: { onaudioprocess?: (event: unknown) => void };
  let stopped = 0;
  const track = {stop: () => {stopped++;}};
  const fake = class {
    sampleRate = 44100; state = 'running'; destination = {};
    async resume() {} async close() {}
    createMediaStreamSource() {return {connect() {},disconnect() {}};}
    createScriptProcessor() { const processor = {connect() {},disconnect() {},onaudioprocess:undefined}; callback = processor;return processor; }
    createGain() {return {gain:{value:1},connect() {},disconnect() {}};}
  };
  const oldWindow = Object.getOwnPropertyDescriptor(globalThis,'window');
  Object.defineProperty(globalThis,'window',{configurable:true,value:{AudioContext:fake}});
  const oldMedia = Object.getOwnPropertyDescriptor(navigator,'mediaDevices');
  Object.defineProperty(navigator,'mediaDevices',{configurable:true,value:{getUserMedia:async()=>({getTracks:()=>[track],getAudioTracks:()=>[track]})}});
  try {
    const chunks: Blob[] = [];
    const meter: number[] = [];
    const recorder = new WavRecorder(blob => chunks.push(blob),(_,seconds) => meter.push(seconds),() => {});
    await recorder.start();
    const pcm = new Float32Array(44100).fill(.5);
    const send = () => callback.onaudioprocess?.({inputBuffer:{getChannelData:()=>pcm}});
    for (let n=0;n<4;n++) send();
    assert.equal(chunks.length,0);send();send();recorder.stop();recorder.stop();
    assert.deepEqual(chunks.map(b=>b.size),[160000,32000]);
    assert.equal(meter.at(-1),6);assert.equal(stopped,1);
    const empty = new WavRecorder(()=>assert.fail('Empty input generated audio'),()=>{},()=>{});
    await empty.start();empty.stop();
  } finally {
    if (oldMedia) Object.defineProperty(navigator,'mediaDevices',oldMedia); else Reflect.deleteProperty(navigator,'mediaDevices');
    if (oldWindow) Object.defineProperty(globalThis,'window',oldWindow); else Reflect.deleteProperty(globalThis,'window');
  }
});
