import { renderHook, waitFor } from '@testing-library/react-native';
import type { ReactNode } from 'react';

import type { PaperRepository } from '@/data/repository';
import type { Paper, ProfileOut } from '@/models/paper';
import { AppStoreProvider } from '@/state/AppStore';
import { realPapers } from '@/test/fixtures';

import { useDeck } from '../useDeck';

jest.mock('@react-native-async-storage/async-storage', () =>
  jest.requireActual('@react-native-async-storage/async-storage/jest/async-storage-mock'),
);

const ready = realPapers.find((p) => p.profile.personality)!;
const pending: Paper = {
  ...ready,
  profile: { status: 'pending', generator_version: 'personality-v2', personality: null },
};

function fakeRepo(profileCalls: string[]): PaperRepository {
  let calls = 0;
  return {
    kind: 'api',
    label: 'test',
    getDeck: async () => ({ papers: [pending], algorithmVersion: 'test', sourceLabel: 'test' }),
    search: async () => ({ papers: [], algorithmVersion: 'test', sourceLabel: 'test' }),
    getPaper: async () => null,
    searchTopics: async () => [],
    getProfile: async (id: string): Promise<ProfileOut | null> => {
      profileCalls.push(id);
      calls += 1;
      return calls < 2 ? pending.profile : ready.profile; // written on the second check
    },
  };
}

test('a card whose profile is still being written fills in when it is ready', async () => {
  const profileCalls: string[] = [];
  const repo = fakeRepo(profileCalls);
  const wrapper = ({ children }: { children: ReactNode }) => (
    <AppStoreProvider repository={repo}>{children}</AppStoreProvider>
  );
  const { result } = await renderHook(() => useDeck(), { wrapper });
  await waitFor(() => expect(result.current.load.status).toBe('ready'));
  expect(result.current.byId.get(pending.id)?.profile.status).toBe('pending');
  await waitFor(() => expect(result.current.byId.get(pending.id)?.profile.status).toBe('ready'), { timeout: 5000 });
  expect(result.current.byId.get(pending.id)?.profile.personality?.about_me.text).toBe(
    ready.profile.personality!.about_me.text,
  );
  expect(profileCalls.every((id) => id === pending.id)).toBe(true);
});
