import { Room, RoomEvent, createLocalAudioTrack } from 'livekit-client';

const status = document.querySelector('#status');
const start = document.querySelector('#start');
const stop = document.querySelector('#stop');
let room;
let track;

start.onclick = async () => {
  try {
    status.textContent = 'Connecting...';
    const identity = `browser-${crypto.randomUUID()}`;
    const tokenResponse = await fetch('/api/token', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({identity, wake_mode: document.querySelector('#mode').value}),
    });
    if (!tokenResponse.ok) throw new Error(await tokenResponse.text());
    const credentials = await tokenResponse.json();
    room = new Room({adaptiveStream: true, dynacast: true});
    room.on(RoomEvent.Disconnected, () => { status.textContent = 'Disconnected'; });
    room.on(RoomEvent.ActiveSpeakersChanged, speakers => {
      status.textContent = speakers.length ? 'Conversation active' : 'Listening';
    });
    await room.connect(credentials.url, credentials.token);
    track = await createLocalAudioTrack({echoCancellation: true, noiseSuppression: true, autoGainControl: true});
    await room.localParticipant.publishTrack(track);
    status.textContent = 'Listening';
    start.disabled = true;
    stop.disabled = false;
  } catch (error) { status.textContent = `Connection error: ${error.message}`; }
};

stop.onclick = async () => {
  track?.stop();
  await room?.disconnect();
  track = undefined;
  room = undefined;
  status.textContent = 'Stopped';
  start.disabled = false;
  stop.disabled = true;
};
