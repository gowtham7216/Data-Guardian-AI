import { useEffect, useRef, useState } from "react";
import { animate, motion as Motion, useReducedMotion } from "framer-motion";

/**
 * Tactile spring button with optional subtle AI shimmer sheen.
 */
export function MotionButton({
  children,
  className = "",
  disabled = false,
  sheen = false,
  type = "button",
  ...props
}) {
  const shouldReduceMotion = useReducedMotion();

  return (
    <Motion.button
      type={type}
      disabled={disabled}
      whileHover={disabled || shouldReduceMotion ? undefined : { y: -1 }}
      whileTap={disabled || shouldReduceMotion ? undefined : { scale: 0.965 }}
      transition={{ type: "spring", stiffness: 520, damping: 32 }}
      className={`${sheen && !disabled ? "btn-sheen" : ""} ${className}`.trim()}
      {...props}
    >
      {children}
    </Motion.button>
  );
}

/**
 * Smoothly animates numeric values (e.g. Quality Score and KPI counters).
 */
export function AnimatedNumber({
  value,
  decimals = 0,
  format = true,
  duration = 0.75,
}) {
  const shouldReduceMotion = useReducedMotion();
  const target = Number(value) || 0;
  const [display, setDisplay] = useState(target);
  const currentRef = useRef(target);

  useEffect(() => {
    if (shouldReduceMotion) return undefined;
    const controls = animate(currentRef.current, target, {
      duration,
      ease: [0.22, 1, 0.36, 1],
      onUpdate: (latest) => {
        currentRef.current = latest;
        setDisplay(latest);
      },
    });
    return () => controls.stop();
  }, [target, shouldReduceMotion, duration]);

  const activeValue = shouldReduceMotion ? target : display;
  const rounded =
    decimals > 0
      ? Number(activeValue.toFixed(decimals))
      : Math.round(activeValue);

  return format ? rounded.toLocaleString() : String(rounded);
}

/**
 * Three-dot animated typing indicator for AI responses.
 */
export function TypingDots() {
  const shouldReduceMotion = useReducedMotion();
  return (
    <span className="inline-flex items-center gap-1" aria-hidden="true">
      {[0, 1, 2].map((i) => (
        <Motion.span
          key={i}
          className="w-1.5 h-1.5 rounded-full bg-indigo-500"
          animate={
            shouldReduceMotion
              ? { opacity: 0.7 }
              : { opacity: [0.35, 1, 0.35], y: [0, -3, 0] }
          }
          transition={
            shouldReduceMotion
              ? undefined
              : {
                  duration: 0.9,
                  repeat: Infinity,
                  delay: i * 0.15,
                  ease: "easeInOut",
                }
          }
        />
      ))}
    </span>
  );
}
