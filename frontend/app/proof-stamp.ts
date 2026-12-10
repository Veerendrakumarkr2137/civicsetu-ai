type Stamp = {
  area: string;
  latitude: number;
  longitude: number;
  accuracy: number;
  capturedMs: number;
};

const stampRatio = 0.33;
const captureDate = new Intl.DateTimeFormat("en-IN", {
  timeZone: "Asia/Kolkata", day: "numeric", month: "short", year: "numeric",
});
const captureTime = new Intl.DateTimeFormat("en-IN", {
  timeZone: "Asia/Kolkata", hour: "numeric", minute: "2-digit", hour12: true,
});

export function proofStampHeight(width: number) {
  return Math.ceil(width * stampRatio);
}

function drawLocator(drawing: CanvasRenderingContext2D, left: number, top: number, size: number,
  latitudeOffset: number, longitudeOffset: number) {
  drawing.save();
  drawing.translate(left, top);
  drawing.fillStyle = "#d7e6d9";
  drawing.fillRect(0, 0, size, size);
  for (const offset of [0.25, 0.5, 0.75]) {
    drawing.beginPath();
    drawing.strokeStyle = offset === 0.5 ? "#819f93" : "#f5faf6";
    drawing.lineWidth = size * 0.018;
    drawing.moveTo(size * offset, 0);
    drawing.lineTo(size * offset, size);
    drawing.moveTo(0, size * offset);
    drawing.lineTo(size, size * offset);
    drawing.stroke();
  }

  const x = size * (0.5 + longitudeOffset * 4);
  const y = size * (0.5 - latitudeOffset * 4);
  const radius = size * 0.12;
  drawing.fillStyle = "#b52d34";
  drawing.beginPath();
  drawing.moveTo(x, y + radius * 0.55);
  drawing.lineTo(x - radius * 0.8, y - radius * 0.49);
  drawing.arc(x, y - radius * 1.1, radius, Math.PI * 0.79, Math.PI * 0.21);
  drawing.closePath();
  drawing.fill();
  drawing.fillStyle = "#fff";
  drawing.beginPath();
  drawing.arc(x, y - radius * 1.1, radius * 0.36, 0, 2 * Math.PI);
  drawing.fill();

  drawing.fillStyle = "#294b40";
  drawing.font = `700 ${size * 0.115}px sans-serif`;
  drawing.textBaseline = "alphabetic";
  drawing.fillText("N ↑", size * 0.065, size * 0.16);
  drawing.fillText("GPS grid", size * 0.065, size * 0.93);
  drawing.restore();
}

export function drawProofStamp(drawing: CanvasRenderingContext2D, frameHeight: number, stamp: Stamp, exact: boolean) {
  const width = drawing.canvas.width;
  const unit = width / 100;
  const padding = 2.2 * unit;
  const tile = proofStampHeight(width) - 2 * padding;
  const x = padding * 2 + tile;
  const maxWidth = width - x - padding;
  const latCell = Math.round(stamp.latitude * 10) / 10;
  const lonCell = Math.round(stamp.longitude * 10) / 10;

  drawing.fillStyle = "#142620";
  drawing.fillRect(0, frameHeight, width, drawing.canvas.height - frameHeight);
  drawLocator(drawing, padding, frameHeight + padding, tile,
    exact ? stamp.latitude - latCell : 0, exact ? stamp.longitude - lonCell : 0);

  const write = (value: string, row: number, size: number, color: string, weight = 500) => {
    drawing.fillStyle = color;
    drawing.textBaseline = "middle";
    drawing.font = `${weight} ${size * unit}px sans-serif`;
    drawing.fillText(value, x, frameHeight + row * unit, maxWidth);
  };
  write("CivicSetu GPS · Reported area", 4.4, 3.15, "#b6cec1", 650);
  const places = stamp.area.split(" › ").filter(Boolean);
  const locality = places.pop() || "Incident area unavailable";
  write(locality, 9.6, 4.55, "#ffffff", 700);
  if (places.length) write(places.reverse().join(", "), 14.3, 3.25, "#c4d8cd");
  const coordinates = exact
    ? `Lat ${stamp.latitude.toFixed(6)}°   Long ${stamp.longitude.toFixed(6)}°`
    : `Approx. GPS ${latCell.toFixed(1)}°, ${lonCell.toFixed(1)}°`;
  write(coordinates, 19.25, 3.42, "#ffffff");
  write(`${captureDate.format(stamp.capturedMs)} · ${captureTime.format(stamp.capturedMs)} IST`, 24.15, 3.42, "#ffffff");
  write(`Device accuracy ±${Math.ceil(stamp.accuracy)} m`, 29.0, 3.2, "#c4d8cd");
}
