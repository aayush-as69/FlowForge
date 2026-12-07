"use client";

export default function Problems({ items }) {
  if (!items?.length) return null;
  return (
    <div role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-800 ring-1 ring-inset ring-red-200">
      <div className="font-medium">Fix these before continuing:</div>
      <ul className="mt-1 list-disc pl-5">{items.map((p, i) => <li key={i}>{p}</li>)}</ul>
    </div>
  );
}
