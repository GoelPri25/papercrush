/**
 * Swipeable card. Right = match, left = pass, tap = open full profile.
 * Buttons call `swipe()` through the ref so gesture and button paths share one animation.
 */
import { useImperativeHandle, type Ref } from 'react';
import { StyleSheet, Text, useWindowDimensions, View } from 'react-native';
import { GestureDetector, useExclusiveGestures, usePanGesture, useTapGesture } from 'react-native-gesture-handler';
import Animated, {
  Extrapolation,
  interpolate,
  useAnimatedStyle,
  useSharedValue,
  withSpring,
  withTiming,
} from 'react-native-reanimated';
import { scheduleOnRN } from 'react-native-worklets';

import type { Paper } from '@/models/paper';
import type { Decision } from '@/state/deck';
import { radius, type } from '@/theme/tokens';
import { useTheme } from '@/theme/useTheme';

import { CardBody } from './CardBody';

export interface SwipeCardHandle {
  swipe(decision: Decision): void;
}

const SWIPE_FRACTION = 0.28;
const VELOCITY_THRESHOLD = 800;

export function SwipeCard({
  paper,
  onDecision,
  onOpen,
  ref,
}: {
  paper: Paper;
  onDecision: (d: Decision) => void;
  onOpen: () => void;
  ref?: Ref<SwipeCardHandle>;
}) {
  const { c } = useTheme();
  const { width } = useWindowDimensions();
  const x = useSharedValue(0);
  const y = useSharedValue(0);
  const threshold = width * SWIPE_FRACTION;

  const fly = (decision: Decision) => {
    'worklet';
    const target = (decision === 'match' ? 1 : -1) * width * 1.5;
    x.set(withTiming(target, { duration: 220 }, (done) => {
      if (done) scheduleOnRN(onDecision, decision);
    }));
  };

  useImperativeHandle(ref, () => ({ swipe: (d) => fly(d) }));

  const pan = usePanGesture({
    activeOffsetX: [-12, 12],
    failOffsetY: [-12, 12], // vertical drags scroll the card instead
    onUpdate: (e) => {
      'worklet';
      x.set(e.translationX);
      y.set(e.translationY * 0.3);
    },
    onDeactivate: (e) => {
      'worklet';
      const goRight = x.get() > threshold || e.velocityX > VELOCITY_THRESHOLD;
      const goLeft = x.get() < -threshold || e.velocityX < -VELOCITY_THRESHOLD;
      if (goRight || goLeft) {
        fly(goRight ? 'match' : 'pass');
      } else {
        x.set(withSpring(0));
      }
      y.set(withSpring(0));
    },
  });
  const tap = useTapGesture({
    onDeactivate: (e) => {
      'worklet';
      if (!e.canceled) scheduleOnRN(onOpen);
    },
  });
  const gesture = useExclusiveGestures(pan, tap);

  const cardStyle = useAnimatedStyle(() => ({
    transform: [
      { translateX: x.get() },
      { translateY: y.get() },
      { rotate: `${interpolate(x.get(), [-width, width], [-12, 12], Extrapolation.CLAMP)}deg` },
    ],
  }));
  const likeStyle = useAnimatedStyle(() => ({
    opacity: interpolate(x.get(), [0, threshold], [0, 1], Extrapolation.CLAMP),
  }));
  const nopeStyle = useAnimatedStyle(() => ({
    opacity: interpolate(x.get(), [-threshold, 0], [1, 0], Extrapolation.CLAMP),
  }));

  return (
    <GestureDetector gesture={gesture}>
      <Animated.View
        style={[styles.card, { shadowColor: c.shadow }, cardStyle]}
        accessible
        accessibilityRole="button"
        accessibilityLabel={`${paper.title}${paper.publication_year ? `, ${paper.publication_year}` : ''}. ${
          paper.profile.personality?.about_me.text ?? ''
        }`}
        accessibilityHint="Opens the full profile. Use the Match and Pass buttons below to decide."
        accessibilityActions={[
          { name: 'activate', label: 'Open profile' },
          { name: 'match', label: 'Match' },
          { name: 'pass', label: 'Pass' },
        ]}
        onAccessibilityAction={(e) => {
          if (e.nativeEvent.actionName === 'activate') onOpen();
          if (e.nativeEvent.actionName === 'match') fly('match');
          if (e.nativeEvent.actionName === 'pass') fly('pass');
        }}>
        <CardBody paper={paper} />
        <Animated.View style={[styles.stamp, styles.like, { borderColor: c.match }, likeStyle]} pointerEvents="none">
          <Text style={[type.title, { color: c.match }]}>MATCH 💘</Text>
        </Animated.View>
        <Animated.View style={[styles.stamp, styles.nope, { borderColor: c.pass }, nopeStyle]} pointerEvents="none">
          <Text style={[type.title, { color: c.pass }]}>PASS 👋</Text>
        </Animated.View>
      </Animated.View>
    </GestureDetector>
  );
}

export function CardPlaceholder({ paper }: { paper: Paper }) {
  return (
    <View style={[styles.card, styles.behind]} importantForAccessibility="no-hide-descendants">
      <CardBody paper={paper} />
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    ...StyleSheet.absoluteFill,
    borderRadius: radius.lg,
    shadowOpacity: 0.18,
    shadowRadius: 16,
    shadowOffset: { width: 0, height: 8 },
    elevation: 6,
  },
  behind: { transform: [{ scale: 0.95 }, { translateY: 14 }], opacity: 0.9 },
  stamp: {
    position: 'absolute',
    top: 28,
    borderWidth: 3,
    borderRadius: 12,
    paddingHorizontal: 12,
    paddingVertical: 4,
    backgroundColor: 'rgba(255,255,255,0.9)',
  },
  like: { left: 20, transform: [{ rotate: '-12deg' }] },
  nope: { right: 20, transform: [{ rotate: '12deg' }] },
});
