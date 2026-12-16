import { useCallback, useEffect, useRef, useState } from "react";

import { getWsBaseUrl } from "../api/client";
import type {
  TranscriptionRecord,
  TranscriptionSegment,
  WSConnectionState,
  WSServerEvent,
} from "../types/transcription";
import { computeAudioRms, downsampleFloat32ToPcm16 } from "../utils/format";

export interface StartSessionOptions {
  title?: string;
  language: string;
  autoSave: boolean;
}

interface UseRealtimeTranscriptionOptions {
  onSaved?: (record: TranscriptionRecord) => void;
  onError?: (message: string) => void;
}

export interface RealtimeTranscriptionState {
  connectionState: WSConnectionState;
  sessionId: string | null;
  activeProvider: string | null;
  committedText: string;
  interimText: string;
  fullText: string;
  primaryLanguage: string | null;
  detectedLanguages: string[];
  segments: TranscriptionSegment[];
  durationSeconds: number;
  rmsLevel: number;
  errorMessage: string | null;
  lastSavedRecord: TranscriptionRecord | null;
  startRecording: (options: StartSessionOptions) => Promise<void>;
  stopRecording: (save?: boolean) => void;
  resetSession: () => void;
}

function mapMediaErrorMessage(err: unknown): string {
  if (err instanceof DOMException) {
    if (err.name === "NotAllowedError" || err.name === "PermissionDeniedError") {
      return "Microphone permission was denied. Please allow mic access in your browser settings.";
    }
    if (err.name === "NotFoundError" || err.name === "DevicesNotFoundError") {
      return "No microphone device was found on this system.";
    }
    if (err.name === "NotReadableError") {
      return "Microphone is currently in use by another application.";
    }
  }
  if (err instanceof Error) return err.message;
  return "Failed to access microphone.";
}

export function useRealtimeTranscription({
  onSaved,
  onError,
}: UseRealtimeTranscriptionOptions = {}): RealtimeTranscriptionState {
  const [connectionState, setConnectionState] = useState<WSConnectionState>("idle");
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [activeProvider, setActiveProvider] = useState<string | null>(null);
  const [committedText, setCommittedText] = useState("");
  const [interimText, setInterimText] = useState("");
  const [fullText, setFullText] = useState("");
  const [primaryLanguage, setPrimaryLanguage] = useState<string | null>(null);
  const [detectedLanguages, setDetectedLanguages] = useState<string[]>([]);
  const [segments, setSegments] = useState<TranscriptionSegment[]>([]);
  const [durationSeconds, setDurationSeconds] = useState(0);
  const [rmsLevel, setRmsLevel] = useState(0);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [lastSavedRecord, setLastSavedRecord] = useState<TranscriptionRecord | null>(null);

  const wsRef = useRef<WebSocket | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const processorRef = useRef<ScriptProcessorNode | null>(null);
  const sourceRef = useRef<MediaStreamAudioSourceNode | null>(null);
  const pingIntervalRef = useRef<number | null>(null);
  const timerIntervalRef = useRef<number | null>(null);
  const startedAtRef = useRef<number | null>(null);
  const pendingSaveRef = useRef<boolean>(true);
  const finalizingRef = useRef<boolean>(false);

  const onSavedRef = useRef(onSaved);
  const onErrorRef = useRef(onError);
  onSavedRef.current = onSaved;
  onErrorRef.current = onError;

  const cleanupMediaAndTimers = useCallback(() => {
    if (pingIntervalRef.current !== null) {
      window.clearInterval(pingIntervalRef.current);
      pingIntervalRef.current = null;
    }
    if (timerIntervalRef.current !== null) {
      window.clearInterval(timerIntervalRef.current);
      timerIntervalRef.current = null;
    }
    if (processorRef.current) {
      processorRef.current.disconnect();
      processorRef.current.onaudioprocess = null;
      processorRef.current = null;
    }
    if (sourceRef.current) {
      sourceRef.current.disconnect();
      sourceRef.current = null;
    }
    if (audioCtxRef.current) {
      void audioCtxRef.current.close().catch(() => undefined);
      audioCtxRef.current = null;
    }
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((track) => track.stop());
      streamRef.current = null;
    }
    setRmsLevel(0);
  }, []);

  const resetSession = useCallback(() => {
    cleanupMediaAndTimers();
    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      wsRef.current.close(1000);
    }
    wsRef.current = null;
    finalizingRef.current = false;
    setConnectionState("idle");
    setSessionId(null);
    setCommittedText("");
    setInterimText("");
    setFullText("");
    setPrimaryLanguage(null);
    setDetectedLanguages([]);
    setSegments([]);
    setDurationSeconds(0);
    setErrorMessage(null);
    setLastSavedRecord(null);
  }, [cleanupMediaAndTimers]);

  const stopRecording = useCallback(
    (save?: boolean) => {
      cleanupMediaAndTimers();
      const ws = wsRef.current;
      if (!ws) {
        setConnectionState("idle");
        return;
      }

      if (ws.readyState === WebSocket.OPEN) {
        finalizingRef.current = true;
        setConnectionState("finalizing");
        ws.send(
          JSON.stringify({
            type: "stop",
            save: save ?? pendingSaveRef.current,
          })
        );
      } else {
        wsRef.current = null;
        setConnectionState("idle");
      }
    },
    [cleanupMediaAndTimers]
  );

  const startRecording = useCallback(
    async (options: StartSessionOptions) => {
      resetSession();
      setErrorMessage(null);
      setConnectionState("connecting");
      pendingSaveRef.current = options.autoSave;

      if (!navigator.mediaDevices?.getUserMedia) {
        const msg =
          "Microphone access requires a modern browser over HTTPS or localhost.";
        setErrorMessage(msg);
        setConnectionState("error");
        onErrorRef.current?.(msg);
        return;
      }

      let mediaStream: MediaStream;
      try {
        mediaStream = await navigator.mediaDevices.getUserMedia({
          audio: {
            channelCount: 1,
            echoCancellation: true,
            noiseSuppression: true,
            autoGainControl: true,
          },
        });
      } catch (err) {
        const msg = mapMediaErrorMessage(err);
        setErrorMessage(msg);
        setConnectionState("error");
        onErrorRef.current?.(msg);
        return;
      }

      streamRef.current = mediaStream;
      const wsUrl = `${getWsBaseUrl()}/ws/transcribe`;
      const ws = new WebSocket(wsUrl);
      ws.binaryType = "arraybuffer";
      wsRef.current = ws;

      let sentStartConfig = false;

      ws.onopen = () => {
        try {
          const AudioCtx =
            window.AudioContext ||
            (window as unknown as { webkitAudioContext: typeof AudioContext })
              .webkitAudioContext;
          const audioCtx = new AudioCtx();
          audioCtxRef.current = audioCtx;

          const source = audioCtx.createMediaStreamSource(mediaStream);
          sourceRef.current = source;

          const processor = audioCtx.createScriptProcessor(4096, 1, 1);
          processorRef.current = processor;

          // Mute feedback loop while keeping audio graph active
          const silentGain = audioCtx.createGain();
          silentGain.gain.value = 0;

          processor.onaudioprocess = (event: AudioProcessingEvent) => {
            const channelData = event.inputBuffer.getChannelData(0);
            const rms = computeAudioRms(channelData);
            setRmsLevel(Math.min(1, rms * 6));

            if (ws.readyState === WebSocket.OPEN && !finalizingRef.current) {
              const pcmBuffer = downsampleFloat32ToPcm16(
                channelData,
                audioCtx.sampleRate,
                16000
              );
              ws.send(pcmBuffer);
            }
          };

          source.connect(processor);
          processor.connect(silentGain);
          silentGain.connect(audioCtx.destination);

          startedAtRef.current = Date.now();
          timerIntervalRef.current = window.setInterval(() => {
            if (startedAtRef.current !== null) {
              setDurationSeconds((Date.now() - startedAtRef.current) / 1000);
            }
          }, 250);

          pingIntervalRef.current = window.setInterval(() => {
            if (ws.readyState === WebSocket.OPEN) {
              ws.send(JSON.stringify({ type: "ping" }));
            }
          }, 25000);

          ws.send(
            JSON.stringify({
              type: "start",
              title: options.title?.trim() || null,
              language: options.language || "auto",
              audio_format: "pcm_s16le",
              sample_rate: 16000,
              auto_save: options.autoSave,
            })
          );
          sentStartConfig = true;
          setConnectionState("recording");
        } catch (err) {
          const msg = mapMediaErrorMessage(err);
          setErrorMessage(msg);
          setConnectionState("error");
          cleanupMediaAndTimers();
          ws.close();
          onErrorRef.current?.(msg);
        }
      };

      ws.onmessage = (event: MessageEvent<string>) => {
        let parsed: WSServerEvent;
        try {
          parsed = JSON.parse(event.data) as WSServerEvent;
        } catch {
          return;
        }

        switch (parsed.type) {
          case "session_started":
            setSessionId(parsed.session_id);
            setActiveProvider(parsed.provider);
            if (!sentStartConfig) {
              setConnectionState("recording");
            }
            break;

          case "partial":
            setCommittedText(parsed.committed_text);
            setInterimText(parsed.interim_text);
            setFullText(parsed.full_text);
            setPrimaryLanguage(parsed.primary_language);
            setDetectedLanguages(parsed.detected_languages);
            setSegments(parsed.segments);
            break;

          case "final":
            setCommittedText(parsed.full_text);
            setInterimText("");
            setFullText(parsed.full_text);
            setPrimaryLanguage(parsed.primary_language);
            setDetectedLanguages(parsed.detected_languages);
            setSegments(parsed.segments);
            setDurationSeconds(parsed.duration_seconds);
            finalizingRef.current = false;
            setConnectionState("idle");
            break;

          case "saved":
            setLastSavedRecord(parsed.transcription);
            onSavedRef.current?.(parsed.transcription);
            break;

          case "error":
            setErrorMessage(parsed.message);
            onErrorRef.current?.(parsed.message);
            if (!parsed.recoverable) {
              cleanupMediaAndTimers();
              finalizingRef.current = false;
              setConnectionState("error");
            }
            break;

          case "pong":
            break;
        }
      };

      ws.onerror = () => {
        const msg = "WebSocket connection failed. Ensure the backend server is running.";
        setErrorMessage(msg);
        setConnectionState("error");
        cleanupMediaAndTimers();
        onErrorRef.current?.(msg);
      };

      ws.onclose = () => {
        cleanupMediaAndTimers();
        wsRef.current = null;
        if (finalizingRef.current) {
          finalizingRef.current = false;
          setConnectionState("idle");
        } else {
          setConnectionState((prev) => (prev === "error" ? "error" : "idle"));
        }
      };
    },
    [cleanupMediaAndTimers, resetSession]
  );

  useEffect(() => {
    return () => {
      cleanupMediaAndTimers();
      if (wsRef.current) {
        wsRef.current.close(1000);
        wsRef.current = null;
      }
    };
  }, [cleanupMediaAndTimers]);

  return {
    connectionState,
    sessionId,
    activeProvider,
    committedText,
    interimText,
    fullText,
    primaryLanguage,
    detectedLanguages,
    segments,
    durationSeconds,
    rmsLevel,
    errorMessage,
    lastSavedRecord,
    startRecording,
    stopRecording,
    resetSession,
  };
}
