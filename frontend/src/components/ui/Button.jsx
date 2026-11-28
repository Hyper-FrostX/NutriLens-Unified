export default function Button({
  variant = "primary",
  size = "md",
  block = false,
  className = "",
  type = "button",
  ...props
}) {
  const variantClass =
    variant === "primary"
      ? "btn--primary"
      : variant === "outline"
        ? "btn--outline"
        : variant === "ghost"
          ? "btn--ghost"
          : variant === "danger"
            ? "btn--danger"
            : "";

  const sizeClass =
    size === "lg" ? "btn--lg" : size === "sm" ? "btn--sm" : size === "icon" ? "btn--icon" : "";

  const classes = [
    "btn",
    variantClass,
    sizeClass,
    block ? "btn--block" : "",
    className,
  ]
    .filter(Boolean)
    .join(" ");

  return <button type={type} className={classes} {...props} />;
}
