import AsyncStorage from '@react-native-async-storage/async-storage';

import { loadAll } from '../persist';

jest.mock('@react-native-async-storage/async-storage', () =>
  require('@react-native-async-storage/async-storage/jest/async-storage-mock'),
);

test('old hard-coded interest keys are dropped and the user re-picks real topics', async () => {
  await AsyncStorage.setItem(
    'papercrush:prefs:v1',
    JSON.stringify({ onboarded: true, interests: ['graphs', 'vision'], lookingFor: 'gnns' }),
  );
  const { prefs } = await loadAll();
  expect(prefs).toEqual({ onboarded: false, interests: [], lookingFor: 'gnns' });
});

test('topic interests round-trip', async () => {
  const topic = { id: 'T10064', name: 'Graph Neural Network Models', keywords: ['GNN', 3] };
  await AsyncStorage.setItem('papercrush:prefs:v1', JSON.stringify({ onboarded: true, interests: [topic] }));
  const { prefs } = await loadAll();
  expect(prefs.onboarded).toBe(true);
  expect(prefs.interests).toEqual([{ ...topic, keywords: ['GNN'] }]);
});
