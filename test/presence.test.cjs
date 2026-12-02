const assert = require('node:assert/strict');
const { EventEmitter } = require('node:events');
const { readFileSync } = require('node:fs');
const { resolve } = require('node:path');
const test = require('node:test');
const { runInNewContext } = require('node:vm');
const { ChannelType, Events, RESTJSONErrorCodes, Routes } = require('discord.js');
const { AudioPlayerStatus, VoiceConnectionStatus } = require('@discordjs/voice');

const root = resolve(__dirname, '..');
const source = readFileSync(resolve(root, 'bot.cjs'), 'utf8');
const flush = () => new Promise(resolve => setImmediate(resolve));
const ids = { listener: '123456789012345670', guild: '123456789012345671', channel: '123456789012345672' };

async function startHarness() {
  const guild = { id: ids.guild, name: 'Guild', available: true };
  const channel = {
    id: ids.channel, guildId: guild.id, guild, name: 'Voice', type: ChannelType.GuildVoice,
    viewable: true, joinable: true, speakable: true,
  };
  const lookups = [];
  const sessions = [];
  const timers = new Set();
  let client;
  let tick;
  let clock = 1000;
  class User {}
  const listener = Object.assign(new User(), { id: ids.listener });
  class Client extends EventEmitter {
    constructor() {
      super();
      client = this;
      this.channels = { fetch: async () => channel };
      this.application = { fetch: async () => ({ owner: listener }) };
      this.rest = {
        get: path => {
          assert.equal(path, Routes.guildVoiceState(ids.guild, ids.listener));
          return new Promise((resolve, reject) => lookups.push({ resolve, reject }));
        },
      };
    }

    async login() { this.emit(Events.ClientReady); }
  }
  const modules = {
    'discord.js': { ChannelType, Client, Events, GatewayIntentBits: {}, RESTJSONErrorCodes, Routes, User },
    'node:fs': { statSync: () => undefined, appendFileSync: () => {} },
    '@discordjs/voice': {
      AudioPlayerStatus, VoiceConnectionStatus, NoSubscriberBehavior: {},
      createAudioPlayer() {
        const player = new EventEmitter();
        player.state = { status: AudioPlayerStatus.Playing };
        player.stop = () => { player.state.status = AudioPlayerStatus.Idle; };
        return player;
      },
      joinVoiceChannel() {
        const connection = new EventEmitter();
        connection.state = { status: VoiceConnectionStatus.Ready };
        connection.destroy = () => { connection.state.status = VoiceConnectionStatus.Destroyed; };
        connection.subscribe = player => { sessions.at(-1).player = player; };
        sessions.push({ connection, capturing: false });
        return connection;
      },
    },
    './audio.cjs': {
      startAudio() {
        const session = sessions.at(-1);
        session.capturing = true;
        session.player.state.status = AudioPlayerStatus.Playing;
        return () => { session.capturing = false; };
      },
    },
  };
  const fakeProcess = new EventEmitter();
  fakeProcess.env = { PC_AUDIO_BOT_TOKEN: 'test-token', PC_AUDIO_CHANNEL_ID: ids.channel };
  runInNewContext(source, {
    __dirname: root, require: name => modules[name] ?? require(name), process: fakeProcess,
    Date: class extends Date { static now() { return clock; } },
    setInterval: callback => { tick = callback; },
    setTimeout: (callback, delay) => {
      const timer = { callback, dueAt: clock + delay };
      timers.add(timer);
      return timer;
    },
    clearTimeout: timer => { timers.delete(timer); },
    console: { log() {}, error: message => assert.fail(message) },
  });
  await flush();
  return {
    client, guild, lookups, sessions,
    elapse(ms) {
      clock += ms;
      for (const timer of timers) {
        if (timer.dueAt <= clock) {
          timers.delete(timer);
          timer.callback();
        }
      }
      tick();
    },
    voiceUpdate(previous, next) {
      client.emit(Events.VoiceStateUpdate, { channelId: previous }, {
        id: ids.listener, guild, channelId: next,
      });
    },
    async confirm(channelId) {
      lookups.shift().resolve({ channel_id: channelId });
      await flush();
    },
  };
}

function assertPaused(session) {
  assert.equal(session.capturing, false);
  assert.equal(session.player.state.status, AudioPlayerStatus.Idle);
}

function assertStopped(session) {
  assertPaused(session);
  assert.equal(session.connection.state.status, VoiceConnectionStatus.Destroyed);
}

test('pauses on a gateway disconnect and leaves as soon as absence is confirmed', async () => {
  const bot = await startHarness();
  assert.equal(bot.sessions.length, 0);
  await bot.confirm(ids.channel);
  assert.equal(bot.sessions.length, 1);
  assert.equal(bot.sessions[0].capturing, true);

  bot.client.emit(Events.ShardDisconnect, { code: 1006 });
  assertPaused(bot.sessions[0]);
  assert.equal(bot.sessions[0].connection.state.status, VoiceConnectionStatus.Ready);
  bot.voiceUpdate(ids.channel, null);
  bot.elapse(1000);
  assert.equal(bot.lookups.length, 0);

  bot.client.emit(Events.ShardResume);
  assert.equal(bot.sessions.length, 1);
  bot.lookups.shift().reject({ code: RESTJSONErrorCodes.UnknownVoiceState });
  await flush();
  assert.equal(bot.sessions.length, 1);
  assertStopped(bot.sessions[0]);

  bot.voiceUpdate(null, ids.channel);
  assert.equal(bot.sessions.length, 2);
  assert.equal(bot.sessions[1].capturing, true);
  bot.voiceUpdate(ids.channel, null);
  assertStopped(bot.sessions[1]);
});

test('resumes on the existing voice connection when presence is verified within four seconds', async () => {
  const bot = await startHarness();
  await bot.confirm(ids.channel);
  const session = bot.sessions[0];
  bot.client.emit(Events.ShardDisconnect, { code: 1006 });
  assertPaused(session);
  bot.elapse(900);

  bot.client.emit(Events.ShardResume);
  assertPaused(session);
  await bot.confirm(ids.channel);
  bot.elapse(4000);
  assert.equal(bot.sessions.length, 1);
  assert.equal(session.connection.state.status, VoiceConnectionStatus.Ready);
  assert.equal(session.capturing, true);
});

test('leaves after four seconds if presence is still unverified, even if the gateway reconnected', async () => {
  const bot = await startHarness();
  await bot.confirm(ids.channel);
  const session = bot.sessions[0];
  bot.client.emit(Events.ShardDisconnect, { code: 1006 });
  bot.elapse(3500);
  bot.client.emit(Events.ShardResume);
  bot.elapse(499);
  assertPaused(session);
  assert.equal(session.connection.state.status, VoiceConnectionStatus.Ready);
  bot.elapse(1);
  assertStopped(session);
  assert.equal(bot.sessions.length, 1);

  await bot.confirm(ids.channel);
  assert.equal(bot.sessions.length, 2);
  assert.equal(bot.sessions[1].capturing, true);
});

test('ignores voice-state lookup results from before a disconnect or a more recent update', async () => {
  const bot = await startHarness();
  bot.client.emit(Events.ShardReconnecting);
  bot.client.emit(Events.ShardReady);
  await bot.confirm(ids.channel); // Startup response arrives after reconnect.
  assert.equal(bot.sessions.length, 0);

  bot.voiceUpdate(ids.channel, null);
  await bot.confirm(ids.channel); // Recovery snapshot predates the voice-state update.
  assert.equal(bot.sessions.length, 0);
  await bot.confirm(null);
  assert.equal(bot.sessions.length, 0);
});

test('stops while the guild is unavailable and retries a failed recovery lookup', async () => {
  const bot = await startHarness();
  await bot.confirm(ids.channel);

  bot.guild.available = false;
  bot.client.emit(Events.GuildUnavailable, bot.guild);
  assertStopped(bot.sessions[0]);

  bot.guild.available = true;
  bot.client.emit(Events.GuildAvailable, bot.guild);
  bot.lookups.shift().reject(new Error('temporary network error'));
  await flush();
  assert.equal(bot.sessions.length, 1);
  bot.elapse(1000);
  assert.equal(bot.lookups.length, 0);
  bot.elapse(4000);
  await bot.confirm(ids.channel);
  assert.equal(bot.sessions.length, 2);
  assert.equal(bot.sessions[1].capturing, true);
});
