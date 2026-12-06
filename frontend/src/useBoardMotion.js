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
  const inflightRef = useRef(new Map());
  const queueRef = useRef(new Map());
  const nodesRef = useRef(new Map());
  const flipRef = useRef(null);
  const appliedRef = useRef(new Set());
  const timersRef = useRef(new Set());
  const bindersRef = useRef(new Map());
  viewRef.current = view;
  latestRef.current = documents;

  function remember(timer) {
    timersRef.current.add(timer);
    return timer;
  }

  function clearPhase(id, phase) {
    setPhases((current) => {
      if (current[id] !== phase) return current;
      const next = { ...current };
      delete next[id];
      return next;
    });
  }

  function dropMotion(id) {
    busyRef.current.delete(id);
    inflightRef.current.delete(id);
    queueRef.current.delete(id);
    appliedRef.current.delete(id);
  }

  function failInPlace(id) {
    dropMotion(id);
    const document = latestRef.current.find((item) => item.id === id);
    if (!document) return;
    setView((current) => ({ ...current, [id]: document.column }));
    setPhases((current) => ({ ...current, [id]: "pulse" }));
    remember(setTimeout(() => clearPhase(id, "pulse"), 450));
  }

  function noteFollowUp(id, column) {
    const dest = inflightRef.current.get(id);
    const queue = queueRef.current.get(id) || [];
    const last = queue.length ? queue[queue.length - 1] : dest;
    if (!last || column === last) return;
    queueRef.current.set(id, [...queue, column]);
  }

  function playNext(id) {
    const document = latestRef.current.find((item) => item.id === id);
    if (!document || document.status === "failed") {
      failInPlace(id);
      return;
    }
    const queue = queueRef.current.get(id) || [];
    while (queue.length && queue[0] === viewRef.current[id]) queue.shift();
    if (!queue.length) {
      queueRef.current.delete(id);
      busyRef.current.delete(id);
      inflightRef.current.delete(id);
      setPhases((current) => {
        if (!(id in current)) return current;
        const next = { ...current };
        delete next[id];
        return next;
      });
      return;
    }
    const to = queue.shift();
    if (queue.length) queueRef.current.set(id, queue);
    else queueRef.current.delete(id);
    begin(id, to, 0);
  }

  function capture() {
    const rects = new Map();
    for (const [id, node] of nodesRef.current) {
      if (appliedRef.current.has(id)) continue;
      rects.set(id, node.getBoundingClientRect());
    }
    return rects;
  }

  function travel(id, to) {
    const document = latestRef.current.find((item) => item.id === id);
    if (!document || document.status === "failed") {
      failInPlace(id);
      return;
    }
    flipRef.current = { traveler: id, rects: capture() };
    setView((current) => ({ ...current, [id]: to }));
    setPhases((current) => ({ ...current, [id]: "travel" }));
  }

  function begin(id, to, delay) {
    const from = viewRef.current[id];
    if (from === to) {
      playNext(id);
      return;
    }
    inflightRef.current.set(id, to);
    busyRef.current.add(id);
    const forward = columnIndex(to) > columnIndex(from);
    const run = () => {
      const document = latestRef.current.find((item) => item.id === id);
      if (!document || document.status === "failed") {
        failInPlace(id);
        return;
      }
      if (forward) {
        setPhases((current) => ({ ...current, [id]: "success" }));
        remember(setTimeout(() => travel(id, to), SUCCESS_MS));
        return;
      }
      travel(id, to);
    };
    if (delay) remember(setTimeout(run, delay));
    else run();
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
    for (const item of intents.follow) noteFollowUp(item.id, item.to);
    for (const id of intents.pulse) {
      dropMotion(id);
      setPhases((current) => ({ ...current, [id]: "pulse" }));
      remember(setTimeout(() => clearPhase(id, "pulse"), 450));
    }
    for (const move of intents.start) begin(move.id, move.to, move.delay);
    setView((current) => {
      const next = { ...intents.view };
      for (const id of busyRef.current) {
        if (id in current) next[id] = current[id];
      }
      return next;
    });
  }, [documents]);

  useEffect(() => {
    const timers = timersRef.current;
    return () => {
      for (const timer of timers) clearTimeout(timer);
    };
  }, []);

  useLayoutEffect(() => {
    const flip = flipRef.current;
    if (!flip) return;
    flipRef.current = null;
    const animated = [];
    for (const [id, first] of flip.rects) {
      const node = nodesRef.current.get(id);
      if (!node || !first) continue;
      const last = node.getBoundingClientRect();
      const dx = first.left - last.left;
      const dy = first.top - last.top;
      if (Math.hypot(dx, dy) < 1) continue;
      appliedRef.current.add(id);
      animated.push({ id, node });
      node.style.transition = "none";
      node.style.transform = `translate(${dx}px, ${dy}px)`;
      requestAnimationFrame(() => {
        requestAnimationFrame(() => {
          if (!node.isConnected) return;
          node.style.transition = `transform ${TRAVEL_MS}ms ease`;
          node.style.transform = "translate(0px, 0px)";
        });
      });
    }
    remember(
      setTimeout(() => {
        for (const item of animated) {
          item.node.style.transition = "";
          item.node.style.transform = "";
          appliedRef.current.delete(item.id);
        }
        inflightRef.current.delete(flip.traveler);
        playNext(flip.traveler);
      }, TRAVEL_MS + 50),
    );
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
