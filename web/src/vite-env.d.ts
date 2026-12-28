/// <reference types="vite/client" />

import type { Method } from "./contract";

type ApiAnswer = { error?: string } & Record<string, unknown>;

export type PywebviewApi = {
  [K in Method]: (...args: unknown[]) => Promise<ApiAnswer | null>;
};

declare global {
  interface Window {
    pywebview?: { api: PywebviewApi };
    receive?: (event: AppEvent) => void;
  }
}

export type AppEvent = {
  type: string;
  page?: PageJson;
  line?: LineJson;
  speaker?: string;
  text?: string;
  reason?: string;
  error?: string;
  changed?: string | string[];
  pass?: string;
  problem?: string;
  id?: string;
  progress?: string;
  new?: string[];
  is_lasting?: boolean;
};

export type LineJson = { start: number; speaker: string; text: string };

export type QuoteJson = { at: number; speaker: string; text: string };

export type NoteContentJson = Record<string, unknown> & {
  kind: string;
  text?: string;
  done?: boolean;
  deadline?: string;
  earlier_deadline?: string;
};

export type NoteJson = {
  id: string;
  group: string;
  content: NoteContentJson;
  quotes: QuoteJson[];
};

export type BlockJson = Record<string, unknown> & {
  id: string;
  kind: string;
  title?: string;
  text?: string;
  columns?: string[];
  rows?: string[][];
  points?: { label: string; value: number; is_marked?: boolean }[];
  unit?: string;
  is_line?: boolean;
  is_message?: boolean;
  nodes?: DiagramNode[];
  edges?: DiagramEdge[];
};

export type DiagramNode = {
  id: string;
  label: string;
  kind: string;
  moved_x?: number;
  moved_y?: number;
};

export type DiagramEdge = {
  source: string;
  target: string;
  label: string;
};

export type PageJson = {
  id: string;
  state: string;
  heading: string;
  title?: string;
  when?: string;
  length?: string;
  them: string;
  app?: string;
  is_call: boolean;
  is_live?: boolean;
  is_improving?: boolean;
  has_audio?: boolean;
  can_undo?: boolean;
  unheard?: string;
  progress?: string;
  text?: string;
  headings: string[];
  notes: NoteJson[];
  lines: LineJson[];
  changes: { at: number; text: string }[];
  opening: [string, boolean][];
  blocks: BlockJson[];
};

export type StartJson = {
  app: string;
  apps: string[];
  microphone: string;
  microphones: string[];
  speaker: string;
  speakers: string[];
  follows_microphone: boolean;
  follows_speaker: boolean;
  default_microphone: string;
  default_speaker: string;
  hint: string;
  ready?: string;
  is_ready_problem?: boolean;
  is_problem?: boolean;
  is_cloud?: boolean;
};

export type PageListItem = { id: string; day: string; heading: string; about: string };

export type TasksJson = {
  mine: import("./contract").OpenTask[];
  theirs: import("./contract").OpenTask[];
  older: number;
};

export type SettingsJson = Record<string, unknown> & {
  needs_setup?: boolean;
  locked?: string[];
  your_name?: string;
  summary_language?: string;
  vocabulary?: string;
  summary_provider?: string;
  summary_url?: string;
  summary_model?: string;
  has_api_key?: boolean;
  language?: string;
  speech_device?: string;
  speech_ready?: boolean;
  keep_audio?: string;
  data_dir?: string;
  in_call?: boolean;
};