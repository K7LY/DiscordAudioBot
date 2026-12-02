const { ChannelType, Client, Events, GatewayIntentBits, RESTJSONErrorCodes, Routes, User } = require('discord.js');
const { appendFileSync, renameSync, statSync } = require('node:fs');
const { join } = require('node:path');
const {
  AudioPlayerStatus, NoSubscriberBehavior, StreamType, VoiceConnectionDisconnectReason,
  VoiceConnectionStatus, createAudioPlayer, createAudioResource, joinVoiceChannel,
} = require('@discordjs/voice');
const { startAudio } = require('./audio.cjs');

const token = process.env.PC_AUDIO_BOT_TOKEN;
const channelId = process.env.PC_AUDIO_CHANNEL_ID;
const logPath = join(process.env.LOCALAPPDATA ?? __dirname, 'DiscordPcAudioBridge', 'diagnostics.log');
const GATEWAY_LEAVE_GRACE_MS = 4000;
delete process.env.PC_AUDIO_BOT_TOKEN;

function diagnostic(message, cause) {
  const detail = [message, cause?.message].filter(Boolean).join(' ').replaceAll(token, '[REDACTED]');
  try {
    if (statSync(logPath, { throwIfNoEntry: false })?.size > 256_000) {
      renameSync(logPath, `${logPath}.old`);
    }
    appendFileSync(logPath, `${new Date().toISOString()} ${detail.replace(/\s+/g, ' ')}\n`);
  } catch {
    // A log failure must not interrupt playback.
  }
  console.log(detail);
}

async function run() {
  if (!/^\d{17,20}$/.test(channelId)) {
    throw new Error('A voice channel ID is required.');
  }
  const client = new Client({ intents: [GatewayIntentBits.Guilds, GatewayIntentBits.GuildVoiceStates] });
  let channel;
  let listenerId;
  let listenerChannelId;
  let listenerPresent = false;
  let presenceCheck;
  let retryPresenceAfter = 0;
  let session;
  let interval;
  let gatewayLeaveTimer;
  let retryAfter = 0;
  let closing = false;
  let gatewayAvailable = true;

  function pauseAudio(current) {
    const stopCapture = current.stopAudio;
    current.stopAudio = undefined;
    try {
      current.player.stop(true);
    } finally {
      stopCapture?.();
    }
  }

  function cancelGatewayLeave() {
    clearTimeout(gatewayLeaveTimer);
    gatewayLeaveTimer = undefined;
  }

  function stop() {
    cancelGatewayLeave();
    const current = session;
    session = undefined;
    if (!current) return;
    try {
      pauseAudio(current);
    } finally {
      if (current.connection.state.status !== VoiceConnectionStatus.Destroyed) current.connection.destroy();
    }
  }

  function shutdown() {
    if (closing) return;
    closing = true;
    clearInterval(interval);
    stop();
    client.destroy();
    if (process.env.PC_AUDIO_MANAGED === '1') process.stdin.pause();
  }

  function canStream() {
    return gatewayAvailable && channel.guild?.available;
  }

  function invalidatePresence() {
    listenerChannelId = undefined;
    presenceCheck = undefined;
    retryPresenceAfter = 0;
  }

  async function confirmPresence() {
    // An uncached REST lookup cannot reuse a voice state from before the outage.
    const lookup = client.rest.get(Routes.guildVoiceState(channel.guildId, listenerId));
    presenceCheck = lookup;
    let observedChannelId = null;
    let failure;
    try {
      const state = await lookup;
      observedChannelId = state.channel_id;
    } catch (error) {
      if (error.code !== RESTJSONErrorCodes.UnknownVoiceState) failure = error;
    }
    if (closing || presenceCheck !== lookup) return;
    presenceCheck = undefined;
    if (!canStream()) {
      invalidatePresence();
      stop();
      return;
    }
    if (failure) {
      retryPresenceAfter = Date.now() + 5000;
      diagnostic('Discord voice presence check failed.', failure);
      return;
    }
    listenerChannelId = observedChannelId ?? null;
    refresh();
  }

  function connect() {
    const player = createAudioPlayer({
      behaviors: { maxMissedFrames: 50, noSubscriber: NoSubscriberBehavior.Play },
    });
    const connection = joinVoiceChannel({
      channelId: channel.id, guildId: channel.guild.id, adapterCreator: channel.guild.voiceAdapterCreator,
      selfDeaf: true, selfMute: false,
    });
    const current = { player, connection, voiceSince: Date.now(), retryAudioAfter: 0 };
    session = current;

    player.on('error', error => restartAudio(current, error));
    player.on(AudioPlayerStatus.Idle, () => {
      if (current.stopAudio) restartAudio(current, new Error('No more Opus frames from the encoder.'));
    });
    connection.on('error', error => diagnostic('Discord voice error.', error));
    connection.on('stateChange', (previous, next) => {
      if (session !== current || previous.status === next.status) return;
      if (previous.status === VoiceConnectionStatus.Ready) current.voiceSince = Date.now();
      if (next.status === VoiceConnectionStatus.Disconnected) {
        const reason = VoiceConnectionDisconnectReason[next.reason] ?? next.reason;
        const code = next.closeCode === undefined ? '' : ` (code ${next.closeCode})`;
        diagnostic(`Discord voice disconnected: ${reason}${code}.`);
      } else if (previous.status === VoiceConnectionStatus.Ready) {
        diagnostic(`Discord voice changed from ready to ${next.status}.`);
      } else if (next.status === VoiceConnectionStatus.Ready) {
        if (player.state.status === AudioPlayerStatus.Playing) diagnostic('Discord voice recovered.');
        current.voiceSince = Date.now();
        refresh();
      }
    });
    connection.subscribe(player);
  }

  function restartAudio(current, error) {
    if (session !== current || !current.stopAudio) return;
    diagnostic('Windows audio capture interrupted.', error);
    current.retryAudioAfter = Date.now() + 1000;
    pauseAudio(current);
  }

  function capture(current) {
    current.captureSince = Date.now();
    try {
      current.stopAudio = startAudio((audio, device) => {
        if (session !== current || !current.stopAudio) return;
        current.deviceName = device.name;
        current.player.play(createAudioResource(audio, { inputType: StreamType.OggOpus }));
      }, error => restartAudio(current, error));
    } catch (error) {
      diagnostic('Windows audio capture could not start.', error);
      current.retryAudioAfter = Date.now() + 1000;
    }
  }

  function reconcile() {
    if (!channel || !listenerId || closing || !gatewayAvailable) return;
    if (!canStream()) {
      invalidatePresence();
      stop();
      return;
    }
    if (listenerChannelId === undefined) {
      if (!presenceCheck && Date.now() >= retryPresenceAfter) confirmPresence().catch(fatal);
      return;
    }
    const present = listenerChannelId === channel.id;
    if (present !== listenerPresent) {
      listenerPresent = present;
      retryAfter = 0;
      diagnostic(present ? 'Listener joined. Connecting to voice.' : 'Listener left. Waiting for voice.');
    }
    if (!present) {
      stop();
      return;
    }
    cancelGatewayLeave();
    const now = Date.now();
    if (!session && now >= retryAfter) {
      connect();
      const current = session;
      current.player.on(AudioPlayerStatus.Playing, () => {
        console.log(`Streaming Windows output: ${current.deviceName}`);
      });
    }
    if (!session) return;
    if (session.connection.state.status !== VoiceConnectionStatus.Ready) {
      if (now - session.voiceSince >= 20_000) {
        diagnostic('Discord voice recovery timed out. Rejoining.');
        retryAfter = now + 3000;
        stop();
      }
      return;
    }
    if (!session.stopAudio && now >= session.retryAudioAfter) {
      capture(session);
    } else if (session.stopAudio && session.player.state.status !== AudioPlayerStatus.Playing
        && now - session.captureSince >= 10_000) {
      restartAudio(session, new Error('No audio became playable within 10 seconds.'));
    }
  }

  function fatal(error) {
    console.error(error.message);
    process.exitCode = 1;
    shutdown();
  }

  function refresh() {
    try {
      reconcile();
    } catch (error) {
      fatal(error);
    }
  }

  client.on('error', fatal);
  client.on(Events.VoiceStateUpdate, (previous, next) => {
    if (closing || !channel || next.id !== listenerId || next.guild.id !== channel.guildId || !canStream()) return;
    if (listenerChannelId === undefined) {
      // If presence changed during the request, discard its potentially older result.
      if (previous.channelId === next.channelId) return;
      presenceCheck = undefined;
    } else {
      listenerChannelId = next.channelId;
    }
    refresh();
  });
  client.on(Events.GuildUnavailable, guild => {
    if (guild.id !== channel?.guildId) return;
    invalidatePresence();
    stop();
    diagnostic('Discord guild unavailable.');
  });
  client.on(Events.GuildAvailable, guild => {
    if (guild.id === channel?.guildId) refresh();
  });
  client.on(Events.ChannelUpdate, (_, updated) => {
    if (updated.id !== channel?.id) return;
    channel = updated;
    refresh();
  });
  client.on(Events.ChannelDelete, deleted => {
    if (deleted.id === channel?.id) fatal(new Error('The configured voice channel was deleted.'));
  });
  function gatewayLost(event) {
    if (!gatewayAvailable) return;
    gatewayAvailable = false;
    invalidatePresence();
    if (!session || gatewayLeaveTimer !== undefined) return;
    pauseAudio(session);
    gatewayLeaveTimer = setTimeout(() => {
      stop();
      diagnostic('Discord gateway grace period expired. Left voice.');
    }, GATEWAY_LEAVE_GRACE_MS);
    diagnostic(`Discord gateway interrupted${event?.code ? ` (code ${event.code})` : ''}.`);
  }
  function gatewayRestored() {
    if (!gatewayAvailable && listenerPresent) diagnostic('Discord gateway recovered.');
    gatewayAvailable = true;
    refresh();
  }
  client.on(Events.ShardDisconnect, gatewayLost);
  client.on(Events.ShardReconnecting, gatewayLost);
  client.on(Events.ShardResume, gatewayRestored);
  client.on(Events.ShardReady, gatewayRestored);
  client.once(Events.ClientReady, async () => {
    try {
      const [voiceChannel, application] = await Promise.all([
        client.channels.fetch(channelId), client.application.fetch(),
      ]);
      if (closing) return;
      channel = voiceChannel;
      if (channel?.type !== ChannelType.GuildVoice) throw new Error('Select a server voice channel.');
      if (!channel.viewable || !channel.joinable || !channel.speakable) {
        throw new Error('Grant this bot View Channel, Connect, and Speak in the voice channel.');
      }
      if (!(application.owner instanceof User)) throw new Error('The bot application needs an individual owner.');
      listenerId = application.owner.id;
      diagnostic(`Ready: ${channel.guild.name} / ${channel.name}`);
      interval = setInterval(refresh, 1000);
      refresh();
    } catch (error) {
      fatal(error);
    }
  });
  process.once('SIGINT', shutdown);
  process.once('SIGTERM', shutdown);
  if (process.env.PC_AUDIO_MANAGED === '1') {
    process.stdin.once('data', shutdown);
    process.stdin.once('end', shutdown);
    process.stdin.resume();
  }
  try {
    await client.login(token);
  } catch (error) {
    if (!closing) throw error;
  }
}

async function main() {
  if (!token) throw new Error('Run the Windows launcher to configure your bot token.');
  await run();
}

main().catch(error => {
  console.error(error.message);
  process.exitCode = 1;
  if (process.env.PC_AUDIO_MANAGED === '1') process.stdin.pause();
});
