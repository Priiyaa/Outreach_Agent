import { fireEvent, render, screen } from "@testing-library/react";
import FilterPanel from "@/components/FilterPanel";
import { DEFAULT_FILTERS, type Filters } from "@/lib/filters";
import type { Meta } from "@/lib/api";

const meta = {
  experience: ["New grad", "Experienced", "Unclear"],
  sponsorship: ["Yes", "No", "Unknown"],
  status: { new: "New" },
} as unknown as Meta;

function panel(filters: Filters) {
  const onChange = vi.fn();
  render(<FilterPanel meta={meta} filters={filters} onChange={onChange} />);
  return onChange;
}

it("best match can't show roles above your level, so Experienced isn't offered there", () => {
  const onChange = panel({ ...DEFAULT_FILTERS, sort: "match" });
  expect(screen.getByLabelText("Experienced")).toBeDisabled();
  expect(screen.getByLabelText("Experienced")).not.toBeChecked();
  expect(screen.getByText(/Sort by newest to see them/)).toBeInTheDocument();
  fireEvent.click(screen.getByLabelText("Unclear")); // untick Unclear: new grad only, not "new grad and experienced"
  expect(onChange).toHaveBeenLastCalledWith(expect.objectContaining({ experience: ["New grad"] }));
});

it("newest first offers every level, and switching to best match drops Experienced", () => {
  const onChange = panel({ ...DEFAULT_FILTERS, sort: "newest", experience: ["Experienced"] });
  expect(screen.getByLabelText("Experienced")).toBeEnabled();
  fireEvent.change(screen.getByDisplayValue("Newest first"), { target: { value: "match" } });
  expect(onChange).toHaveBeenLastCalledWith(expect.objectContaining({ sort: "match", experience: [] }));
});
