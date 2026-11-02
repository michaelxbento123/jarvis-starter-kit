import { useEffect, useMemo, useState } from "react";
import type { JarvisMode } from "@shared/types";

interface Props {
  size: number;
  mode: JarvisMode;
  showLabel?: boolean;
}

interface Tick {
  angle: number;
  len: number;
}

interface Particle {
  x: number;
  y: number;
  s: number;
  o: number;
}

// Ported 1:1 from docs/design/JarvisOrb.dc.html's constructor logic so the
// generated tick/particle layout matches the prototype exactly.
function buildTicks(): Tick[] {
  return Array.from({ length: 36 }, (_, i) => ({
    angle: i * 10,
    len: i % 3 === 0 ? 10 : 5,
  }));
}

function buildParticles(): Particle[] {
  const rand = (min: number, max: number) => min + Math.random() * (max - min);
  return Array.from({ length: 90 }, () => {
    const r = Math.pow(Math.random(), 1.6) * 46;
    const a = Math.random() * Math.PI * 2;
    return {
      x: 50 + Math.cos(a) * r,
      y: 50 + Math.sin(a) * r,
      s: rand(1.5, 3.5),
      o: rand(0.35, 1),
    };
  });
}

export function JarvisOrb({ size, mode, showLabel = true }: Props) {
  const ticks = useMemo(buildTicks, []);
  const particles = useMemo(buildParticles, []);
  const [amp, setAmp] = useState(1);

  useEffect(() => {
    const id = setInterval(() => {
      setAmp(mode === "speaking" ? 0.85 + Math.random() * 0.35 : 1);
    }, 160);
    return () => clearInterval(id);
  }, [mode]);

  const coreSize = Math.round(size * 0.34 * amp);
  const label = mode === "speaking" ? "__ASSISTANT_UPPER__ // SPEAKING" : mode === "listening" ? "__ASSISTANT_UPPER__ // LISTENING" : mode === "thinking" ? "__ASSISTANT_UPPER__ // THINKING" : "__ASSISTANT_UPPER__ // STANDBY";

  return (
    <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 10 }}>
      <div style={{ position: "relative", width: size, height: size, display: "flex", alignItems: "center", justifyContent: "center" }}>
        <div
          style={{
            position: "absolute",
            inset: 0,
            borderRadius: "50%",
            background: "radial-gradient(circle, rgba(58,214,255,0.08) 0%, transparent 70%)",
          }}
        />

        <div
          style={{
            position: "absolute",
            width: "92%",
            height: "92%",
            borderRadius: "50%",
            animation: "jarvis-spin 90s linear infinite",
          }}
        >
          {ticks.map((t, i) => (
            <div
              key={i}
              style={{
                position: "absolute",
                left: "50%",
                top: "50%",
                width: 1,
                height: "50%",
                transformOrigin: "top",
                transform: `rotate(${t.angle}deg)`,
              }}
            >
              <div
                style={{
                  position: "absolute",
                  top: 0,
                  left: -1,
                  width: 2,
                  height: t.len,
                  background: "rgba(190,235,255,0.55)",
                }}
              />
            </div>
          ))}
        </div>

        <div
          style={{
            position: "absolute",
            width: "78%",
            height: "78%",
            borderRadius: "50%",
            border: "1.5px solid rgba(58,214,255,0.65)",
            boxShadow: "0 0 18px rgba(58,214,255,0.25)",
          }}
        />

        <div
          style={{
            position: "absolute",
            width: "78%",
            height: "78%",
            borderRadius: "50%",
            borderBottom: "5px solid #3ad6ff",
            borderLeft: "5px solid transparent",
            borderRight: "5px solid transparent",
            borderTop: "5px solid transparent",
            opacity: 0.9,
            transform: "rotate(20deg)",
          }}
        />

        <div
          style={{
            position: "absolute",
            width: "64%",
            height: "64%",
            borderRadius: "50%",
            border: "2px dashed rgba(190,235,255,0.7)",
            animation: "jarvis-spin-rev 50s linear infinite",
          }}
        />

        <div style={{ position: "relative", width: coreSize, height: coreSize, transition: "width 0.18s ease, height 0.18s ease" }}>
          <div
            style={{
              position: "absolute",
              inset: 0,
              borderRadius: "50%",
              background:
                "radial-gradient(circle, #ffffff 0%, #9be9ff 18%, #3ad6ff 42%, rgba(58,214,255,0.05) 72%)",
              filter: "blur(1px)",
              animation: "jarvis-flicker 0.6s ease-in-out infinite",
            }}
          />
          {particles.map((p, i) => (
            <div
              key={i}
              style={{
                position: "absolute",
                left: `${p.x}%`,
                top: `${p.y}%`,
                width: p.s,
                height: p.s,
                borderRadius: "50%",
                background: "#dff6ff",
                opacity: p.o,
                boxShadow: "0 0 4px rgba(159,235,255,0.8)",
              }}
            />
          ))}
        </div>
      </div>

      {showLabel && (
        <div style={{ fontFamily: "var(--font-body)", fontSize: 10, letterSpacing: 2, color: "var(--text-body)" }}>
          {label}
        </div>
      )}
    </div>
  );
}
