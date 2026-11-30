const { spawn } = require('node:child_process');
const { existsSync, readdirSync } = require('node:fs');
const { join } = require('node:path');

const runtime = join(__dirname, 'runtime');
const portablePython = join(runtime, 'python', 'python.exe');
const bundled = existsSync(portablePython);

function encoderPath() {
  if (!bundled) return 'ffmpeg';
  const root = join(runtime, 'ffmpeg');
  for (const folder of readdirSync(root)) {
    const candidate = join(root, folder, 'bin', 'ffmpeg.exe');
    if (existsSync(candidate)) return candidate;
  }
  throw new Error('FFmpeg is missing. Run the DiscordAudioBot installer again.');
}

function startAudio(onAudio, onError) {
  const env = { ...process.env };
  delete env.PC_AUDIO_BOT_TOKEN;
  const options = { env, windowsHide: true };
  const python = bundled ? portablePython : join(__dirname, '.venv', 'Scripts', 'python.exe');
  const capture = spawn(python,
    ['-B', '-u', join(__dirname, 'capture.py')], { ...options, stdio: ['ignore', 'pipe', 'pipe'] });
  let encoder;
  let stopped = false;
  let header = Buffer.alloc(0);

  function stop() {
    if (stopped) return;
    stopped = true;
    capture.kill();
    encoder?.kill();
  }

  function watch(child, label) {
    let details = '';
    child.stderr.on('data', data => { details = (details + data).slice(-4000); });
    child.on('error', error => { if (!stopped) onError(error); });
    child.on('close', code => {
      if (!stopped) onError(new Error(`${label} stopped (${code}) ${details.trim()}`));
    });
  }

  function readHeader(data) {
    header = Buffer.concat([header, data]);
    const newline = header.indexOf(10);
    if (newline === -1 && header.length < 8192) return;
    capture.stdout.off('data', readHeader);
    try {
      const device = JSON.parse(header.subarray(0, newline).toString());
      encoder = spawn(encoderPath(), [
        '-hide_banner', '-loglevel', 'error', '-probesize', '32', '-analyzeduration', '0',
        '-f', 's16le', '-ar', String(device.rate), '-ac', String(device.channels), '-i', 'pipe:0',
        '-ar', '48000', '-ac', '2', '-c:a', 'libopus', '-b:a', '96k', '-frame_duration', '20',
        '-page_duration', '20000', '-flush_packets', '1', '-f', 'opus', 'pipe:1',
      ], { ...options, stdio: ['pipe', 'pipe', 'pipe'] });
      watch(encoder, 'FFmpeg');
      encoder.stdin.on('error', error => {
        if (!stopped && error.code !== 'EPIPE') onError(error);
      });
      encoder.stdin.write(header.subarray(newline + 1));
      header = Buffer.alloc(0);
      capture.stdout.pipe(encoder.stdin);
      onAudio(encoder.stdout, device);
    } catch (error) {
      onError(error);
    }
  }

  watch(capture, 'WASAPI');
  capture.stdout.on('data', readHeader);
  return stop;
}

module.exports = { startAudio };
