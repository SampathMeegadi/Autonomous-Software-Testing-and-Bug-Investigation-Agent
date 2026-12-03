import { useEffect, useMemo, useRef, useState } from "react";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { CameraControls, ContactShadows, Line, RoundedBox } from "@react-three/drei";
import * as THREE from "three";
import { HOTSPOTS, LLM_PROVIDERS, STATION_ANGLES, type Hotspot } from "./content";

const C = {
  ink: "#16222E",
  steel: "#5B6B7B",
  rail: "#C9D2DC",
  floor: "#EEF1F4",
  blue: "#2B59D9",
  green: "#178A62",
  red: "#C93B4E",
  amber: "#D99A0B",
  white: "#FFFFFF",
};
const TRACK_R = 6.2;
/** Overview camera, pulled back further on narrow/tall panels so the whole loop fits. */
function overview(aspect: number): [number, number, number, number, number, number] {
  const f = Math.max(1, (aspect < 1 ? 1.75 : 1.55) / Math.max(aspect, 0.5));
  return [0, 12.5 * f, 17.5 * f, 0, 0.8, 0];
}

interface Props {
  selectedId: string | null;
  onSelect: (id: string | null) => void;
  reducedMotion: boolean;
}

function useHover() {
  const [hovered, setHovered] = useState(false);
  useEffect(() => {
    document.body.style.cursor = hovered ? "pointer" : "";
    return () => {
      document.body.style.cursor = "";
    };
  }, [hovered]);
  return {
    hovered,
    bind: {
      onPointerOver: (e: { stopPropagation: () => void }) => {
        e.stopPropagation();
        setHovered(true);
      },
      onPointerOut: () => setHovered(false),
    },
  };
}

/* ── Labels ──────────────────────────────────────────────────────────────
   Labels are ordinary DOM buttons in one overlay (keyboard + screen-reader
   accessible). A projector inside the canvas moves them every frame by
   writing CSS transforms directly — no extra React roots, no re-renders. */

interface Anchor {
  key: string;
  text: string;
  spot?: Hotspot;            // clickable hotspot label
  pos: [number, number, number];
  className: string;
}

function labelHeight(h: Hotspot): number {
  if (h.id === "supervisor") return 3.0;
  if (h.kind === "gate") return 1.1;
  if (h.id === "safety") return 2.4;
  if (h.id === "knowledge") return 1.4;
  if (h.id === "llm") return 1.2;
  return 1.7;
}

function llmPoints(): [number, number, number][] {
  return LLM_PROVIDERS.map((_, i) => {
    const a = (i / LLM_PROVIDERS.length) * Math.PI * 2;
    return [Math.cos(a) * 3.0, 5.6 + (i === LLM_PROVIDERS.length - 1 ? -0.4 : 0), Math.sin(a) * 3.0];
  });
}

const ANCHORS: Anchor[] = [
  ...HOTSPOTS.map((h) => ({
    key: h.id,
    text: h.title,
    spot: h,
    pos: [h.position[0], h.position[1] + labelHeight(h), h.position[2]] as [number, number, number],
    className: `lp-scene-label kind-${h.kind}${h.kind === "gate" ? " is-small" : ""}`,
  })),
  ...llmPoints().map((p, i) => ({
    key: `llm-tag-${i}`,
    text: LLM_PROVIDERS[i] + (i === LLM_PROVIDERS.length - 1 ? " (local)" : ""),
    pos: [p[0], p[1] + 0.5, p[2]] as [number, number, number],
    className: "lp-scene-tag",
  })),
];

function LabelProjector({ els }: { els: React.MutableRefObject<(HTMLElement | null)[]> }) {
  const v = useMemo(() => new THREE.Vector3(), []);
  useFrame(({ camera, size }) => {
    ANCHORS.forEach((a, i) => {
      const el = els.current[i];
      if (!el) return;
      v.set(a.pos[0], a.pos[1], a.pos[2]).project(camera);
      const visible = v.z < 1 && Math.abs(v.x) < 1.2 && Math.abs(v.y) < 1.2;
      const x = ((v.x + 1) / 2) * size.width;
      const y = ((1 - v.y) / 2) * size.height;
      el.style.transform = `translate(-50%, -50%) translate(${x.toFixed(1)}px, ${y.toFixed(1)}px)`;
      el.style.visibility = visible ? "visible" : "hidden";
      el.style.zIndex = String(Math.round((1 - v.z) * 1000));
    });
  });
  return null;
}

/* ── Station shapes: each agent gets its own silhouette ─────────────────── */

function StationBody({ id, color }: { id: string; color: string }) {
  const mat = <meshStandardMaterial color={color} roughness={0.45} metalness={0.1} />;
  switch (id) {
    case "requirement": // stacked sheets
      return (
        <group>
          {[0, 1, 2].map((i) => (
            <RoundedBox key={i} args={[1.3, 0.12, 1.7]} radius={0.04} position={[i * 0.05, 0.12 + i * 0.16, -i * 0.05]} rotation={[0, i * 0.12, 0]}>
              {i === 2 ? <meshStandardMaterial color={C.white} roughness={0.6} /> : mat}
            </RoundedBox>
          ))}
        </group>
      );
    case "generation": // block with code ribs
      return (
        <group>
          <RoundedBox args={[1.5, 0.9, 1.2]} radius={0.08} position={[0, 0.45, 0]}>{mat}</RoundedBox>
          {[-0.25, 0, 0.25].map((y, i) => (
            <mesh key={i} position={[-0.1 + i * 0.08, 0.5 + y, 0.61]}>
              <boxGeometry args={[0.9 - i * 0.2, 0.06, 0.02]} />
              <meshStandardMaterial color={C.white} />
            </mesh>
          ))}
        </group>
      );
    case "execution": // rotating drum
      return (
        <group>
          <mesh position={[0, 0.5, 0]} rotation={[0, 0, Math.PI / 2]}>
            <cylinderGeometry args={[0.55, 0.55, 1.4, 32]} />
            {mat}
          </mesh>
          <mesh position={[0, 0.5, 0]} rotation={[0, 0, Math.PI / 2]}>
            <torusGeometry args={[0.56, 0.05, 12, 40]} />
            <meshStandardMaterial color={C.blue} />
          </mesh>
        </group>
      );
    case "investigation": // magnifier
      return (
        <group position={[0, 0.75, 0]} rotation={[0.3, 0.4, -0.5]}>
          <mesh>
            <torusGeometry args={[0.55, 0.1, 16, 48]} />
            {mat}
          </mesh>
          <mesh>
            <circleGeometry args={[0.5, 40]} />
            <meshStandardMaterial color="#DCE6FB" transparent opacity={0.6} side={THREE.DoubleSide} />
          </mesh>
          <mesh position={[0, -0.95, 0]}>
            <cylinderGeometry args={[0.09, 0.11, 0.8, 16]} />
            {mat}
          </mesh>
        </group>
      );
    case "bugreport": // ticket with notch
      return (
        <group position={[0, 0.55, 0]} rotation={[-0.15, 0.3, 0]}>
          <RoundedBox args={[1.5, 1.0, 0.14]} radius={0.06}>{mat}</RoundedBox>
          <mesh position={[0, 0.18, 0.08]}>
            <boxGeometry args={[1.0, 0.08, 0.02]} />
            <meshStandardMaterial color={C.white} />
          </mesh>
          <mesh position={[-0.15, -0.05, 0.08]}>
            <boxGeometry args={[0.7, 0.06, 0.02]} />
            <meshStandardMaterial color={C.white} />
          </mesh>
          <mesh position={[0.55, -0.3, 0.08]}>
            <circleGeometry args={[0.12, 24]} />
            <meshStandardMaterial color={C.red} />
          </mesh>
        </group>
      );
    case "regression": // ring lock
      return (
        <group position={[0, 0.7, 0]}>
          <mesh>
            <octahedronGeometry args={[0.6, 0]} />
            {mat}
          </mesh>
          <mesh rotation={[Math.PI / 2, 0, 0]}>
            <torusGeometry args={[0.85, 0.05, 12, 48]} />
            <meshStandardMaterial color={C.green} />
          </mesh>
        </group>
      );
    default:
      return null;
  }
}

function Station({ spot, active, onSelect, reducedMotion }: {
  spot: Hotspot; active: boolean; onSelect: (id: string) => void; reducedMotion: boolean;
}) {
  const ref = useRef<THREE.Group>(null);
  const { hovered, bind } = useHover();
  useFrame((_, dt) => {
    if (!ref.current) return;
    const target = active || hovered ? 0.35 : 0;
    ref.current.position.y = THREE.MathUtils.damp(ref.current.position.y, target, 6, dt);
    if (spot.id === "execution" && !reducedMotion) ref.current.rotation.y += dt * 0.4;
  });
  const color = active ? C.blue : hovered ? "#2F3F50" : C.ink;
  return (
    <group position={spot.position}>
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.01, 0]}>
        <circleGeometry args={[1.25, 48]} />
        <meshStandardMaterial color={active ? "#DCE6FB" : C.white} />
      </mesh>
      <group ref={ref} {...bind} onClick={(e) => { e.stopPropagation(); onSelect(spot.id); }}>
        <StationBody id={spot.id} color={color} />
      </group>
    </group>
  );
}

function Supervisor({ active, onSelect, reducedMotion }: { active: boolean; onSelect: (id: string) => void; reducedMotion: boolean }) {
  const ring = useRef<THREE.Mesh>(null);
  const { hovered, bind } = useHover();
  useFrame((_, dt) => {
    if (ring.current && !reducedMotion) ring.current.rotation.z += dt * 0.6;
  });
  const color = active ? C.blue : hovered ? "#2F3F50" : C.ink;
  return (
    <group {...bind} onClick={(e) => { e.stopPropagation(); onSelect("supervisor"); }}>
      <mesh position={[0, 1.1, 0]}>
        <cylinderGeometry args={[0.35, 0.6, 2.2, 6]} />
        <meshStandardMaterial color={color} roughness={0.4} />
      </mesh>
      <mesh ref={ring} position={[0, 2.35, 0]} rotation={[Math.PI / 2, 0, 0]}>
        <torusGeometry args={[0.55, 0.06, 12, 6]} />
        <meshStandardMaterial color={C.blue} emissive={C.blue} emissiveIntensity={0.35} />
      </mesh>
      {STATION_ANGLES.map((deg) => {
        const a = (deg * Math.PI) / 180;
        return (
          <Line
            key={deg}
            points={[[0, 2.1, 0], [Math.cos(a) * (TRACK_R - 1.2), 0.9, Math.sin(a) * (TRACK_R - 1.2)]]}
            color={C.rail}
            lineWidth={1}
            dashed
            dashSize={0.25}
            gapSize={0.18}
          />
        );
      })}
    </group>
  );
}

function SafetyDome({ active, onSelect }: { active: boolean; onSelect: (id: string) => void }) {
  const spot = HOTSPOTS.find((h) => h.id === "safety")!;
  const { hovered, bind } = useHover();
  return (
    <group position={spot.position} {...bind} onClick={(e) => { e.stopPropagation(); onSelect("safety"); }}>
      <mesh>
        <sphereGeometry args={[2.0, 40, 20, 0, Math.PI * 2, 0, Math.PI / 2]} />
        <meshStandardMaterial color={C.blue} transparent opacity={active || hovered ? 0.2 : 0.1} side={THREE.DoubleSide} depthWrite={false} />
      </mesh>
      <mesh>
        <sphereGeometry args={[2.01, 18, 8, 0, Math.PI * 2, 0, Math.PI / 2]} />
        <meshBasicMaterial color={C.blue} wireframe transparent opacity={active || hovered ? 0.45 : 0.22} />
      </mesh>
    </group>
  );
}

function KnowledgeStack({ active, onSelect, reducedMotion }: { active: boolean; onSelect: (id: string) => void; reducedMotion: boolean }) {
  const spot = HOTSPOTS.find((h) => h.id === "knowledge")!;
  const ref = useRef<THREE.Group>(null);
  const { hovered, bind } = useHover();
  useFrame(({ clock }) => {
    if (ref.current && !reducedMotion) ref.current.position.y = Math.sin(clock.elapsedTime * 1.2) * 0.08;
  });
  const tones = ["#2B59D9", "#5B7FE6", "#8CA6EE", "#BFCDF6"];
  return (
    <group position={spot.position} {...bind} onClick={(e) => { e.stopPropagation(); onSelect("knowledge"); }}>
      <group ref={ref}>
        {tones.map((t, i) => (
          <RoundedBox key={i} args={[1.2, 0.14, 0.9]} radius={0.04} position={[0, 0.3 + i * 0.22, 0]} rotation={[0, i * 0.18, 0]}>
            <meshStandardMaterial color={active || hovered ? t : i === 0 ? C.ink : t} roughness={0.5} />
          </RoundedBox>
        ))}
      </group>
    </group>
  );
}

function LlmChain({ active, onSelect, reducedMotion }: { active: boolean; onSelect: (id: string) => void; reducedMotion: boolean }) {
  const ref = useRef<THREE.Group>(null);
  const { hovered, bind } = useHover();
  useFrame(({ clock }) => {
    // gentle bob only: the provider tags are projected from fixed positions
    if (ref.current && !reducedMotion) ref.current.position.y = Math.sin(clock.elapsedTime * 0.9) * 0.06;
  });
  const pts = useMemo(() => llmPoints(), []);
  return (
    <group ref={ref} {...bind} onClick={(e) => { e.stopPropagation(); onSelect("llm"); }}>
      <Line points={[...pts, pts[0]]} color={active || hovered ? C.blue : C.rail} lineWidth={1.2} />
      {pts.map((p, i) => (
        <group key={i} position={p}>
          <mesh>
            <sphereGeometry args={[i === pts.length - 1 ? 0.32 : 0.24, 24, 16]} />
            <meshStandardMaterial color={i === pts.length - 1 ? C.steel : active || hovered ? C.blue : C.ink} />
          </mesh>
        </group>
      ))}
    </group>
  );
}

function Gate({ spot, active, onSelect }: { spot: Hotspot; active: boolean; onSelect: (id: string) => void }) {
  const { hovered, bind } = useHover();
  const angle = Math.atan2(spot.position[2], spot.position[0]);
  return (
    <group position={spot.position} rotation={[0, -angle, 0]} {...bind} onClick={(e) => { e.stopPropagation(); onSelect(spot.id); }}>
      <mesh position={[0, 0, 0]} rotation={[0, Math.PI / 2, 0]}>
        <torusGeometry args={[0.75, 0.09, 12, 32, Math.PI]} />
        <meshStandardMaterial color={C.amber} emissive={C.amber} emissiveIntensity={active || hovered ? 0.45 : 0.12} />
      </mesh>
    </group>
  );
}

/** Data packets travelling round the loop: green after a pass, red after a failure. */
function Packets({ reducedMotion }: { reducedMotion: boolean }) {
  const refs = useRef<(THREE.Mesh | null)[]>([]);
  const offsets = useMemo(() => [0, 0.17, 0.42, 0.61, 0.83], []);
  useFrame(({ clock }) => {
    const t = clock.elapsedTime * (reducedMotion ? 0.015 : 0.05);
    refs.current.forEach((m, i) => {
      if (!m) return;
      const u = ((t + offsets[i]) % 1) * Math.PI * 2 - Math.PI / 2;
      m.position.set(Math.cos(u) * TRACK_R, 0.22, Math.sin(u) * TRACK_R);
    });
  });
  return (
    <>
      {offsets.map((_, i) => (
        <mesh key={i} ref={(m) => { refs.current[i] = m; }}>
          <sphereGeometry args={[0.16, 16, 12]} />
          <meshStandardMaterial color={i === 2 ? C.red : i % 2 ? C.green : C.blue} emissive={i === 2 ? C.red : C.blue} emissiveIntensity={0.25} />
        </mesh>
      ))}
    </>
  );
}

function Track() {
  const pts = useMemo(() => {
    const out: [number, number, number][] = [];
    for (let i = 0; i <= 128; i++) {
      const a = (i / 128) * Math.PI * 2;
      out.push([Math.cos(a) * TRACK_R, 0.05, Math.sin(a) * TRACK_R]);
    }
    return out;
  }, []);
  return (
    <>
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.02, 0]}>
        <ringGeometry args={[TRACK_R - 0.35, TRACK_R + 0.35, 128]} />
        <meshStandardMaterial color={C.white} />
      </mesh>
      <Line points={pts} color={C.rail} lineWidth={1.5} />
    </>
  );
}

function CameraRig({ selectedId }: { selectedId: string | null }) {
  const ref = useRef<CameraControls>(null);
  const aspect = useThree((s) => s.size.width / Math.max(1, s.size.height));
  useEffect(() => {
    const c = ref.current;
    if (!c) return;
    const spot = HOTSPOTS.find((h) => h.id === selectedId);
    // On wide screens the headline sits on the left and the detail panel on the right:
    // slide the framing so the model is never hidden behind either overlay.
    const wide = aspect > 1.25;
    if (!spot) {
      const [px, py, pz, tx, ty, tz] = overview(aspect);
      const k = wide ? 1.12 : 1; // a little more room so the loop clears the headline
      c.setLookAt(px * k, py * k, pz * k, tx, ty, tz, true);
      return;
    }
    const [x, y, z] = spot.position;
    const len = Math.hypot(x, z) || 1;
    const out = spot.id === "llm" ? 0 : spot.id === "supervisor" ? 0 : 8.5;
    const camY = spot.id === "llm" ? 11 : y + 5.5;
    const cx = x + (x / len) * out + (spot.id === "llm" ? 0.01 : 0);
    const cz = z + (z / len) * out + (spot.id === "llm" || spot.id === "supervisor" ? 8 : 0);
    c.setLookAt(cx, camY, cz, x, y + 0.6, z, true);
  }, [selectedId, aspect]);

  // Shift the rendered image sideways (in screen space) so the model clears the
  // headline (overview) or the docked detail panel (focused). Eased every frame.
  const shift = useRef(0);
  useFrame(({ camera, size }, dt) => {
    const cam = camera as THREE.PerspectiveCamera;
    const wideNow = size.width / Math.max(1, size.height) > 1.25;
    const target = !wideNow ? 0 : selectedId ? 0.14 : -0.17;
    const next = THREE.MathUtils.damp(shift.current, target, 4, dt);
    shift.current = next;
    // set every frame (cheap) so a resized canvas never keeps a stale offset
    cam.setViewOffset(size.width, size.height, next * size.width, 0, size.width, size.height);
  });

  return (
    <CameraControls
      ref={ref}
      makeDefault
      minDistance={4}
      maxDistance={28}
      maxPolarAngle={Math.PI / 2.15}
      smoothTime={0.6}
    />
  );
}

export default function PipelineScene({ selectedId, onSelect, reducedMotion }: Props) {
  const select = (id: string) => onSelect(id === selectedId ? null : id);
  const labelEls = useRef<(HTMLElement | null)[]>([]);
  const agents = HOTSPOTS.filter((h) => h.kind === "agent" && h.id !== "supervisor");
  const gates = HOTSPOTS.filter((h) => h.kind === "gate");

  return (
    <div className="lp-scene-wrap">
    <Canvas
      dpr={[1, 2]}
      camera={{ position: [0, 14, 20], fov: 40 }}
      onPointerMissed={() => onSelect(null)}
      aria-label="Explorable 3D model of the testing pipeline"
    >
      <color attach="background" args={["#F4F6F8"]} />
      <fog attach="fog" args={["#F4F6F8", 30, 60]} />
      <hemisphereLight args={["#FFFFFF", "#C9D2DC", 1.1]} />
      <directionalLight position={[6, 12, 8]} intensity={1.4} />

      <mesh rotation={[-Math.PI / 2, 0, 0]}>
        <circleGeometry args={[60, 64]} />
        <meshBasicMaterial color="#F4F6F8" />
      </mesh>
      <ContactShadows position={[0, 0.03, 0]} opacity={0.35} scale={22} blur={2.4} far={6} />

      <Track />
      <Packets reducedMotion={reducedMotion} />
      <Supervisor active={selectedId === "supervisor"} onSelect={select} reducedMotion={reducedMotion} />
      {agents.map((s) => (
        <Station key={s.id} spot={s} active={selectedId === s.id} onSelect={select} reducedMotion={reducedMotion} />
      ))}
      <SafetyDome active={selectedId === "safety"} onSelect={select} />
      <KnowledgeStack active={selectedId === "knowledge"} onSelect={select} reducedMotion={reducedMotion} />
      <LlmChain active={selectedId === "llm"} onSelect={select} reducedMotion={reducedMotion} />
      {gates.map((g) => (
        <Gate key={g.id} spot={g} active={selectedId === g.id} onSelect={select} />
      ))}

      <LabelProjector els={labelEls} />
      <CameraRig selectedId={selectedId} />
    </Canvas>
    <div className="lp-scene-labels">
      {ANCHORS.map((a, i) =>
        a.spot ? (
          <button
            key={a.key}
            ref={(el) => { labelEls.current[i] = el; }}
            type="button"
            className={`${a.className}${selectedId === a.key ? " is-active" : ""}`}
            onClick={() => select(a.key)}
            aria-pressed={selectedId === a.key}
          >
            {a.text}
          </button>
        ) : (
          <span key={a.key} ref={(el) => { labelEls.current[i] = el; }} className={a.className} aria-hidden="true">
            {a.text}
          </span>
        )
      )}
    </div>
    </div>
  );
}
