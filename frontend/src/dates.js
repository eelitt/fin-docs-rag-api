function asDate(value) {
  if (!value) return null;
  const date = value instanceof Date ? value : new Date(value);
  if (Number.isNaN(date.getTime())) return null;
  return date;
}

function pad(number) {
  return String(number).padStart(2, "0");
}

export function formatDate(date) {
  return `${pad(date.getDate())}/${pad(date.getMonth() + 1)}/${date.getFullYear()}`;
}

export function formatTime(date) {
  return `${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

export function formatBoardWhen(value) {
  const date = asDate(value);
  if (!date) return value ? String(value) : "";
  const time = formatTime(date);
  if (date.toDateString() === new Date().toDateString()) return `Today, ${time}`;
  return `${formatDate(date)}, ${time}`;
}

export function formatUploadedLine(value) {
  const date = asDate(value);
  if (!date) return "Uploaded";
  if (date.toDateString() === new Date().toDateString()) return `Uploaded today at ${formatTime(date)}`;
  return `Uploaded ${formatDate(date)}`;
}
