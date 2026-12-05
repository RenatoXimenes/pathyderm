import React, { useState, useEffect, useRef } from 'react';
import { logoFrames } from './AnimatedLogoFrames';

export const PathRAGLogo: React.FC<{ className?: string, animate?: boolean, onClick?: (e: React.MouseEvent<SVGSVGElement>) => void }> = ({ className = "w-12 h-12", animate = false, onClick }) => {
    const fps = 24;
    const [currentFrame, setCurrentFrame] = useState(0);
    const [hasAnimated, setHasAnimated] = useState(animate);

    const stateRef = useRef({
        direction: 1, // 1 for forward, -1 for backward
        frame: 0,
        animating: animate,
        prevAnimateProp: animate
    });

    // Handle prop change to trigger animation
    useEffect(() => {
        if (animate && !stateRef.current.prevAnimateProp) {
            stateRef.current.animating = true;
            stateRef.current.direction = 1;
        }
        if (animate && !hasAnimated) {
            setHasAnimated(true);
        }
        stateRef.current.prevAnimateProp = animate;
    }, [animate, hasAnimated]);

    useEffect(() => {
        let animationFrameId: number;
        let lastTime = performance.now();

        const loop = (time: number) => {
            const st = stateRef.current;
            if (!st.animating) {
                // If we stopped animating, don't request another frame
                // Set frame to 0 to ensure it's at the default state
                if (st.frame !== 0) {
                    st.frame = 0;
                    setCurrentFrame(0);
                }

                // We still need to loop to catch when animating becomes true again
                // A better pattern is to only loop when animating, but since we rely on it, 
                // let's just use requestAnimationFrame normally and return early here.
                animationFrameId = requestAnimationFrame(loop);
                return;
            }

            animationFrameId = requestAnimationFrame(loop);

            const timeSincelast = time - lastTime;
            const msPerFrame = 1000 / fps;

            if (timeSincelast >= msPerFrame) {
                lastTime = time - Math.min(timeSincelast % msPerFrame, msPerFrame);

                let nextFrame = st.frame + st.direction;

                if (nextFrame >= logoFrames.length) {
                    nextFrame = logoFrames.length - 2; // Start going backwards
                    st.direction = -1;
                } else if (nextFrame < 0) {
                    if (st.direction === -1) {
                        nextFrame = 0;
                        st.direction = 1;
                        st.animating = false; // Stop the animation cycle completely
                        st.frame = 0;
                        setCurrentFrame(0);
                        return; // Done
                    }
                }

                if (st.animating) {
                    st.frame = Math.max(0, Math.min(nextFrame, logoFrames.length - 1));
                    setCurrentFrame(st.frame);
                }
            }
        };

        animationFrameId = requestAnimationFrame(loop);
        return () => cancelAnimationFrame(animationFrameId);
    }, [fps]);

    const handleAvatarClick = (e: React.MouseEvent<SVGSVGElement>) => {
        if (!stateRef.current.animating) {
            setHasAnimated(true);
            stateRef.current.animating = true;
            stateRef.current.direction = 1;
        }
        if (onClick) {
            onClick(e);
        }
    };

    return (
        <svg
            xmlns="http://www.w3.org/2000/svg"
            viewBox="0 0 1280 720"
            className={`${className} cursor-pointer`}
            onClick={handleAvatarClick}
            style={{ color: 'rgba(59,130,246,1)' }} // "the same color as the pq icon is now black"
            preserveAspectRatio="xMidYMid meet"
        >
            {!hasAnimated ? (
                <g dangerouslySetInnerHTML={{ __html: logoFrames[0] || '' }} />
            ) : (
                logoFrames.map((frameHtml, index) => (
                    <g
                        key={index}
                        style={{ display: index === currentFrame ? 'block' : 'none' }}
                        dangerouslySetInnerHTML={{ __html: frameHtml }}
                    />
                ))
            )}
        </svg>
    );
};
