import AsyncStorage from '@react-native-async-storage/async-storage';

import { loadAll } from '../persist';

jest.mock('@react-native-async-storage/async-storage', () =>
  require('@react-native-async-storage/async-storage/jest/async-storage-mock'),
);

test('topic picks from older versions are dropped; the deck comes from the looking-for text', async () => {
  const topic = { id: 'T10064', name: 'Graph Neural Network Models', keywords: ['GNN'] };
  await AsyncStorage.setItem(
    'papercrush:prefs:v1',
    JSON.stringify({ onboarded: true, interests: [topic], lookingFor: 'graph neural networks' }),
  );
  const { prefs } = await loadAll();
  expect(prefs).toEqual({ onboarded: true, interests: [], lookingFor: 'graph neural networks' });
});

test('without a looking-for text the user is asked for one again', async () => {
  await AsyncStorage.setItem('papercrush:prefs:v1', JSON.stringify({ onboarded: true, interests: ['graphs'] }));
  const { prefs } = await loadAll();
  expect(prefs).toEqual({ onboarded: false, interests: [], lookingFor: '' });
});
