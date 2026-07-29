import {
  Room,
  RoomEvent,
  Track,
  createLocalAudioTrack,
} from 'livekit-client';

const controls = {
  status: document.querySelector('#status'),
  start: document.querySelector('#start'),
  stop: document.querySelector('#stop'),
  mode: document.querySelector('#mode'),
  microphone: document.querySelector('#microphone'),
  speaker: document.querySelector('#speaker'),
};

let room;
let microphoneTrack;
let sessionEventTopic = 'evatar.framework.session.events';
const remoteAudioElements = new Set();

function setState(state, detail = '') {
  document.body.dataset.state = state;
  controls.status.textContent = detail || {
    idle: 'Idle',
    connecting: 'Connecting',
    listening: 'Listening',
    thinking: 'Thinking',
    speaking: 'Speaking',
    interrupted: 'Interrupted',
    error: 'Error',
  }[state] || state;
}

function decodeSessionEvent(payload, topic) {
  if (topic !== sessionEventTopic) return undefined;
  try {
    const event = JSON.parse(new TextDecoder().decode(payload));
    if (event.version !== 1 || typeof event.name !== 'string' || event.payload === null || typeof event.payload !== 'object') {
      return undefined;
    }
    return event;
  } catch {
    return undefined;
  }
}

function reduceSessionEvent(event) {
  if (event.kind === 'error') return setState('error', 'Agent unavailable');
  if (event.kind === 'interruption') return setState('interrupted');
  if (event.name === 'agent_state_changed') {
    const state = event.payload.new_state;
    if (state === 'thinking' || state === 'speaking' || state === 'listening') setState(state);
  }
  if (event.name === 'closed') setState('idle', 'Session closed');
}

async function applySpeakerDevice(element) {
  const deviceId = controls.speaker.value;
  if (deviceId && typeof element.setSinkId === 'function') await element.setSinkId(deviceId);
}

async function attachRemoteAudio(track) {
  const element = track.attach();
  element.autoplay = true;
  element.hidden = true;
  await applySpeakerDevice(element);
  document.body.append(element);
  remoteAudioElements.add(element);
}

function removeRemoteAudio(track) {
  for (const element of track.detach()) {
    remoteAudioElements.delete(element);
    element.remove();
  }
}

async function refreshDevices() {
  const devices = await navigator.mediaDevices.enumerateDevices();
  const previousInput = controls.microphone.value;
  const previousOutput = controls.speaker.value;
  controls.microphone.replaceChildren(new Option('Default microphone', ''));
  controls.speaker.replaceChildren(new Option('Default speaker', ''));
  devices.filter(device => device.kind === 'audioinput').forEach((device, index) => {
    controls.microphone.add(new Option(device.label || `Microphone ${index + 1}`, device.deviceId));
  });
  devices.filter(device => device.kind === 'audiooutput').forEach((device, index) => {
    controls.speaker.add(new Option(device.label || `Speaker ${index + 1}`, device.deviceId));
  });
  controls.microphone.value = previousInput;
  controls.speaker.value = previousOutput;
}

async function disconnect() {
  microphoneTrack?.stop();
  microphoneTrack = undefined;
  await room?.disconnect();
  room = undefined;
  for (const element of remoteAudioElements) element.remove();
  remoteAudioElements.clear();
  controls.start.disabled = false;
  controls.stop.disabled = true;
  setState('idle');
}

controls.start.onclick = async () => {
  if (room) return;
  controls.start.disabled = true;
  try {
    setState('connecting');
    const identity = `browser-${crypto.randomUUID()}`;
    const tokenResponse = await fetch('/api/token', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({identity, wake_mode: controls.mode.value}),
    });
    if (!tokenResponse.ok) throw new Error(await tokenResponse.text());
    const credentials = await tokenResponse.json();
    if (typeof credentials.session_event_topic === 'string') {
      sessionEventTopic = credentials.session_event_topic;
    }

    room = new Room({adaptiveStream: true, dynacast: true});
    room.on(RoomEvent.Disconnected, () => void disconnect());
    room.on(RoomEvent.TrackSubscribed, track => {
      if (track.kind === Track.Kind.Audio) void attachRemoteAudio(track).catch(error => setState('error', error.message));
    });
    room.on(RoomEvent.TrackUnsubscribed, track => {
      if (track.kind === Track.Kind.Audio) removeRemoteAudio(track);
    });
    room.on(RoomEvent.DataReceived, (payload, _participant, _kind, topic) => {
      const event = decodeSessionEvent(payload, topic);
      if (event) reduceSessionEvent(event);
    });
    room.on(RoomEvent.Reconnecting, () => setState('connecting', 'Reconnecting'));
    room.on(RoomEvent.Reconnected, () => setState('listening'));

    await room.connect(credentials.url, credentials.token);
    await room.startAudio();
    const deviceId = controls.microphone.value || undefined;
    microphoneTrack = await createLocalAudioTrack({
      deviceId,
      echoCancellation: true,
      noiseSuppression: true,
      autoGainControl: true,
      channelCount: 1,
    });
    await room.localParticipant.publishTrack(microphoneTrack, {source: Track.Source.Microphone});
    await refreshDevices();
    setState('listening');
    controls.stop.disabled = false;
  } catch (error) {
    await disconnect();
    controls.start.disabled = false;
    setState('error', error instanceof Error ? error.message : 'Connection failed');
  }
};

controls.stop.onclick = () => void disconnect();
controls.speaker.onchange = () => {
  for (const element of remoteAudioElements) void applySpeakerDevice(element);
};
window.addEventListener('beforeunload', () => {
  microphoneTrack?.stop();
  room?.disconnect();
});

void refreshDevices().catch(() => undefined);
