import { act, render, screen } from '@testing-library/react-native';

import { DeckLoading } from '../DeckLoading';

test('loading shows the search, then playful steps one by one', async () => {
  jest.useFakeTimers();
  await render(<DeckLoading query="bone segmentation" />);
  expect(screen.getByText(/Reading your vibe: “bone segmentation”/)).toBeTruthy();
  expect(screen.queryByText(/Getting the tea/)).toBeNull();
  await act(async () => {
    jest.advanceTimersByTime(2500 * 10);
  });
  expect(screen.getByText(/Getting the tea on each one/)).toBeTruthy();
  expect(screen.queryByText(/judge|OpenAlex|scout|meaning/i)).toBeNull();
  expect(screen.getByText(/Lining up your matches…/)).toBeTruthy(); // the last step stays
  jest.useRealTimers();
});
