import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { motionIntents, SUCCESS_MS, TRAVEL_MS } from "./boardMotion";
import { columnIndex } from "./fields";

export function useBoardMotion(documents) {
  const [view, setView] = useState({});
  const [phases, setPhases] = useState({});
  const viewRef = useRef(view);
  const previousRef = useRef([]);
  const latestRef = useRef(documents);
  const busyRef = useRef(new Set());
  const nodesRef = useRef(new Map());
  const rectsRef = useRef(new Map());
  const appliedRef = useRef(new Set());
  const timersRef = useRef(new Set());
  const bindersRef = useRef(new Map());
  viewRef.current = view;
  latestRef.current = documents;

  function remember(timer) {
    timersRef.current.add(timer);
    return timer;
  }

  function finish(id) {
    busyRef.current.delete(id);
    appliedRef.current.delete(id);
    setPhases((current) => {
      if (!(id in current)) return current;
      const next = { ...current };
      delete next[id];
      return next;
    });
    const document = latestRef.current.find((item) => item.id === id);
    if (!document) return;
    const at = viewRef.current[id];
    if (document.status === "failed") {
      if (at !== document.column) setView((current) => ({ ...current, [id]: document.column }));
      setPhases((current) => ({ ...current, [id]: "pulse" }));
      remember(setTimeout(() => clearPhase(id, "pulse"), 450));
      return;
    }
    if (at !== document.column) beginTravel(id);
  }

  function clearPhase(id, phase) {
    setPhases((current) => {
      if (current[id] !== phase) return current;
      const next = { ...current };
      delete next[id];
      return next;
    });
  }

  function beginTravel(id) {
    const document = latestRef.current.find((item) => item.id === id);
    if (!document || document.status === "failed") {
      finish(id);
      return;
    }
    const node = nodesRef.current.get(id);
    if (node) rectsRef.current.set(id, node.getBoundingClientRect());
    else rectsRef.current.delete(id);
    setView((current) => ({ ...current, [id]: document.column }));
    setPhases((current) => ({ ...current, [id]: "travel" }));
  }

  function runMove(move) {
    const document = latestRef.current.find((item) => item.id === move.id);
    if (!document || document.status === "failed") {
      finish(move.id);
      return;
    }
    const from = viewRef.current[document.id] ?? move.from;
    if (from === document.column) {
      finish(document.id);
      return;
    }
    if (columnIndex(document.column) > columnIndex(from)) {
      setPhases((current) => ({ ...current, [document.id]: "success" }));
      remember(setTimeout(() => beginTravel(document.id), SUCCESS_MS));
      return;
    }
    beginTravel(document.id);
  }

  useEffect(() => {
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const intents = motionIntents({
      previous: previousRef.current,
      documents,
      view: viewRef.current,
      busy: busyRef.current,
      reduced,
    });
    previousRef.current = documents;
    setView(intents.view);
    for (const id of intents.pulse) {
      setPhases((current) => ({ ...current, [id]: "pulse" }));
      remember(setTimeout(() => clearPhase(id, "pulse"), 450));
    }
    let cancelled = false;
    const pending = new Set();
    const localTimers = [];
    for (const move of intents.start) {
      busyRef.current.add(move.id);
      pending.add(move.id);
      const timer = setTimeout(() => {
        pending.delete(move.id);
        if (cancelled) {
          busyRef.current.delete(move.id);
          return;
        }
        runMove(move);
      }, move.delay);
      localTimers.push(timer);
    }
    return () => {
      cancelled = true;
      for (const timer of localTimers) clearTimeout(timer);
      for (const id of pending) busyRef.current.delete(id);
    };
  }, [documents]);

  useEffect(() => {
    const timers = timersRef.current;
    return () => {
      for (const timer of timers) clearTimeout(timer);
    };
  }, []);

  useLayoutEffect(() => {
    for (const [id, phase] of Object.entries(phases)) {
      if (phase !== "travel" || appliedRef.current.has(id)) continue;
      appliedRef.current.add(id);
      const node = nodesRef.current.get(id);
      const first = rectsRef.current.get(id);
      if (!node || !first) {
        remember(setTimeout(() => finish(id), 0));
        continue;
      }
      const last = node.getBoundingClientRect();
      const dx = first.left - last.left;
      const dy = first.top - last.top;
      if (Math.hypot(dx, dy) < 1) {
        remember(setTimeout(() => finish(id), 0));
        continue;
      }
      node.style.transition = "none";
      node.style.transform = `translate(${dx}px, ${dy}px)`;
      requestAnimationFrame(() => {
        requestAnimationFrame(() => {
          if (!node.isConnected) return;
          node.style.transition = `transform ${TRAVEL_MS}ms ease`;
          node.style.transform = "translate(0px, 0px)";
        });
      });
      remember(
        setTimeout(() => {
          node.style.transition = "";
          node.style.transform = "";
          finish(id);
        }, TRAVEL_MS + 50),
      );
    }
  }, [phases, view]);

  return {
    columnOf(document) {
      return view[document.id] ?? document.column;
    },
    phaseOf(document) {
      return phases[document.id] || "";
    },
    bindCard(id) {
      let binder = bindersRef.current.get(id);
      if (!binder) {
        binder = (node) => {
          if (node) nodesRef.current.set(id, node);
          else nodesRef.current.delete(id);
        };
        bindersRef.current.set(id, binder);
      }
      return binder;
    },
  };
}
