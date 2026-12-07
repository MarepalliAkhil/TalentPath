import { useEffect, useState } from 'react';
import { assistant } from '@/lib/brand';
import { hiraSources, type HiraPose } from '@/lib/images';

export type { HiraPose };

/**
 * HIRA, the retro diamond mascot (she), from public/hira/ (docs/DESIGN.md, "HIRA image slots").
 * Uses the pose's sized copies (src/generated/images.json), then hira.webp, then a clean "HI" initials
 * avatar, so a missing file never shows a broken image. `framed` puts her in a round badge (small spots
 * such as the chat bubble use the `avatar` pose this way); `float` makes her drift gently (not with
 * "Reduce motion").
 */
export function HiraAvatar({
  pose,
  size = 56,
  framed,
  float = false,
  priority = false,
}: {
  pose?: HiraPose;
  size?: number;
  framed?: boolean;
  float?: boolean;
  priority?: boolean;
}) {
  const sources = hiraSources(pose);
  const [index, setIndex] = useState(0);
  useEffect(() => setIndex(0), [pose]);
  const round = framed ?? (pose === 'avatar' || size <= 40);
  const style = { width: size, height: size };

  if (index >= sources.length) {
    return (
      <span
        aria-hidden="true"
        style={style}
        className="inline-flex shrink-0 select-none items-center justify-center rounded-full bg-primary font-display font-semibold text-white"
      >
        <span style={{ fontSize: Math.round(size * 0.36) }}>HI</span>
      </span>
    );
  }
  const source = sources[index];
  return (
    <img
      src={source.src}
      srcSet={source.srcSet}
      sizes={`${size}px`}
      alt=""
      aria-hidden="true"
      width={size}
      height={size}
      style={style}
      loading={priority ? 'eager' : 'lazy'}
      decoding="async"
      className={`shrink-0 select-none ${round ? 'rounded-full bg-primary-soft object-cover ring-1 ring-white/60' : 'object-contain drop-shadow-[0_6px_14px_rgb(8_14_28/0.25)]'} ${float ? 'hira-float' : ''}`}
      onError={() => setIndex((i) => i + 1)}
      data-testid="hira-image"
      data-pose={index === 0 && pose ? pose : 'default'}
      title={assistant.display}
    />
  );
}
