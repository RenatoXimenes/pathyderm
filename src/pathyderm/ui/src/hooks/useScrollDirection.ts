import { useState, useEffect, useRef } from 'react';

/**
 * Detects scroll direction from any scrollable container using capture-phase listeners.
 * Returns 'up' or 'down'. Only activates on mobile (< 768px).
 */
export function useScrollDirection(threshold = 10): 'up' | 'down' {
    const [direction, setDirection] = useState<'up' | 'down'>('up');
    const lastScrollY = useRef(0);
    const lastTarget = useRef<EventTarget | null>(null);
    const ticking = useRef(false);

    useEffect(() => {
        const handleScroll = (e: Event) => {
            // Only on mobile
            if (window.innerWidth >= 768) {
                setDirection('up'); // always show on desktop
                return;
            }

            const target = e.target as HTMLElement | Document;
            let currentY: number;

            if (target === document || target === document.documentElement) {
                currentY = window.scrollY;
            } else if (target instanceof HTMLElement) {
                currentY = target.scrollTop;
            } else {
                return;
            }

            // Reset tracking when switching scroll targets
            if (lastTarget.current !== target) {
                lastTarget.current = target;
                lastScrollY.current = currentY;
                return;
            }

            if (ticking.current) return;
            ticking.current = true;

            requestAnimationFrame(() => {
                const diff = currentY - lastScrollY.current;

                if (Math.abs(diff) > threshold) {
                    setDirection(diff > 0 ? 'down' : 'up');
                    lastScrollY.current = currentY;
                }

                ticking.current = false;
            });
        };

        // Capture phase catches scroll from ALL elements
        window.addEventListener('scroll', handleScroll, { capture: true, passive: true });

        return () => {
            window.removeEventListener('scroll', handleScroll, { capture: true });
        };
    }, [threshold]);

    return direction;
}
