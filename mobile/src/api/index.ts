import * as SecureStore from 'expo-secure-store';
import { createApi } from './client';

import { checkTeamServer, readStoredTeam, teamTransport, verifiedTeamRecord, type TeamConnection } from './teamConnection';

export const teamBuild = process.env.EXPO_PUBLIC_TEAM_BUILD === '1';
const teamKey = 'didgo.team.connection.v1';
function readTeam() {
  try {
    return readStoredTeam(SecureStore.getItem(teamKey) ?? '');
  } catch {
    return null;
  }
}
const team = teamBuild ? readTeam() : null;
export async function checkCurrentTeam() {
  return team ? checkTeamServer(team) : false;
}
export const teamSetupRequired = teamBuild && !team;
export function needsTeamConfirmation(candidate: TeamConnection) {
  return !!team && candidate.access !== team.access;
}
export async function saveVerifiedTeam(candidate: TeamConnection, confirmedRotation = false) {
  if (!teamBuild || (team && candidate.access !== team.access && !confirmedRotation &&
    (candidate.origin === team.origin || candidate.origin === team.draftOrigin))) return false;
  if (!await checkTeamServer(candidate)) return false;
  await SecureStore.setItemAsync(teamKey, verifiedTeamRecord(candidate, team, confirmedRotation), {
    keychainAccessible: SecureStore.WHEN_UNLOCKED_THIS_DEVICE_ONLY,
  });
  return true;
}

export const apiOrigin = teamBuild ? (team?.origin ?? 'https://unconfigured.invalid') : (process.env.EXPO_PUBLIC_API_URL || 'http://127.0.0.1:8000').replace(/\/$/, '');
// Only for per-user local storage. Authentication and HTTP remain origin-bound.
export const draftOrigin = team?.draftOrigin ?? apiOrigin;
const url = new URL(apiOrigin);
if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password || url.search || url.hash || url.pathname !== '/') {
  throw new Error('EXPO_PUBLIC_API_URL에는 서버 원점 주소만 입력해 주세요.');
}
if (!__DEV__ && url.protocol !== 'https:') throw new Error('배포 앱은 HTTPS API 주소가 필요합니다.');
const key = `didgo.session.${apiOrigin.replace(/[^a-zA-Z0-9._-]/g, '_')}`;
export const api = createApi(apiOrigin, {
  read: () => SecureStore.getItemAsync(key),
  save: (value) => SecureStore.setItemAsync(key, value, { keychainAccessible: SecureStore.WHEN_UNLOCKED_THIS_DEVICE_ONLY }),
  clear: () => SecureStore.deleteItemAsync(key),
}, teamBuild ? teamTransport(team) : undefined);
