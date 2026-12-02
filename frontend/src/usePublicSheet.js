import { useEffect, useState } from "react";
import { fundName, matchesFund } from "./fields";

export function usePublicSheet() {
  const [sheet, setSheet] = useState(null);
  const [sheetError, setSheetError] = useState("");
  const [query, setQuery] = useState("");
  const [selectedIsin, setSelectedIsin] = useState("");
  const [isinA, setIsinA] = useState("");
  const [isinB, setIsinB] = useState("");
  const [comparison, setComparison] = useState(null);
  const [compareError, setCompareError] = useState("");
  const [question, setQuestion] = useState("");
  const [asking, setAsking] = useState(false);
  const [answer, setAnswer] = useState(null);
  const [askError, setAskError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    fetch("/sheet", { signal: controller.signal })
      .then(async (response) => {
        const body = await response.json();
        if (!response.ok) throw new Error(body.error || "unavailable");
        return body;
      })
      .then((body) => {
        const funds = body.funds || [];
        setSheet(body);
        setIsinA(funds[0]?.isin || "");
        setIsinB(funds[1]?.isin || "");
      })
      .catch((error) => {
        if (error.name !== "AbortError") setSheetError(error.message || "unavailable");
      });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (!isinA || !isinB || isinA === isinB) {
      setComparison(null);
      setCompareError("");
      return undefined;
    }
    const controller = new AbortController();
    const params = new URLSearchParams({ isin_a: isinA, isin_b: isinB });
    fetch(`/compare?${params}`, { signal: controller.signal })
      .then(async (response) => {
        const body = await response.json();
        if (!response.ok) throw new Error(body.error || "unavailable");
        return body;
      })
      .then((body) => {
        setComparison(body);
        setCompareError("");
      })
      .catch((error) => {
        if (error.name !== "AbortError") {
          setComparison(null);
          setCompareError(error.message || "unavailable");
        }
      });
    return () => controller.abort();
  }, [isinA, isinB]);

  async function submitQuestion(event) {
    event.preventDefault();
    setAsking(true);
    setAskError("");
    setAnswer(null);
    try {
      const response = await fetch("/ask", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ caller: "demo", question }),
      });
      const body = await response.json();
      if (!response.ok) {
        setAskError(body.error || "unavailable");
        return;
      }
      setAnswer(body);
    } catch {
      setAskError("unavailable");
    } finally {
      setAsking(false);
    }
  }

  const funds = sheet?.funds || [];
  const shown = funds
    .filter((fund) => matchesFund(fund, query))
    .sort((a, b) => fundName(a).localeCompare(fundName(b)));

  return {
    funds: shown,
    total: funds.length,
    query,
    setQuery,
    sheetError,
    selected: funds.find((fund) => fund.isin === selectedIsin),
    setSelectedIsin,
    isinA,
    setIsinA,
    isinB,
    setIsinB,
    allFunds: funds,
    comparison,
    compareError,
    question,
    setQuestion,
    submitQuestion,
    asking,
    answer,
    askError,
  };
}
