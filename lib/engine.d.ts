export interface HomeApproval {
  id: number;
  kind: string;
  title: string;
  risk: string;
  consequence: string;
  status: string;
  createdAt: string;
  snoozedUntil: string | null;
}
export interface HomeChore {
  id: number;
  title: string;
  room: string;
  assignee: string;
  freqDays: number;
  nextDue: string;
  lastDone: string | null;
  streak: number;
  doneCount: number;
}
export interface HomeShoppingItem {
  id: number;
  name: string;
  qty: number;
  bought: boolean;
}
export interface HomePantryItem {
  id: number;
  name: string;
  qty: number;
  unit: string;
  lowAt: number;
  expires: string | null;
}
export interface HomeMaintenance {
  id: number;
  title: string;
  freqDays: number;
  nextDue: string;
  lastDone: string | null;
}
export interface HomeReminder {
  id: number;
  title: string;
  due: string;
  done: boolean;
}
export interface HomeFollowUp {
  id: number;
  title: string;
  done: boolean;
  createdAt: string;
}
export interface HomeState {
  preferences: Record<string, string>;
  chores: HomeChore[];
  shopping: HomeShoppingItem[];
  pantry: HomePantryItem[];
  maintenance: HomeMaintenance[];
  reminders: HomeReminder[];
  followUps: HomeFollowUp[];
  approvals: HomeApproval[];
  counters: {
    chore: number; shopping: number; pantry: number; maintenance: number;
    reminder: number; followUp: number; approval: number;
  };
}
export interface HomeResult {
  state: HomeState;
  tool: string;
  plan: string;
  reply: string;
  verified: boolean;
  mode: string;
}
export function blankState(): HomeState;
export function handle(
  state: HomeState,
  command: string,
  options?: { now?: Date | string; geminiAnswer?: string; mode?: string }
): HomeResult;
export function briefing(state: HomeState, now: Date): string;
export function lowStock(state: HomeState): HomePantryItem[];
export function expiring(state: HomeState, now: Date, days?: number): [HomePantryItem, number][];
