import "./styles.css";

export const metadata = {
  title: "Student Attendance",
  description: "Class registers and personal attendance records.",
};

export default function Layout({ children }) {
  return <html lang="en"><body>{children}</body></html>;
}
