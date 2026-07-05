const Heatmap = ({ prediction, heatmapImage, fadeOut }) => {
  return (
    <div style={{
      opacity: fadeOut ? 0 : 1,
      transition: "opacity 0.4s ease",
      width: "100%",
      display: "flex",
      flexDirection: "column",
      gap: "0.5rem",
    }}>
      <div style={{
        fontSize: "0.95rem",
        fontWeight: "700",
        color: "#1f2937",
      }}>
        🔥 Grad-CAM Heatmap
      </div>

      <div style={{
        width: "100%",
        height: "250px",
        borderRadius: "8px",
        overflow: "hidden",
        border: "1px solid #e5e7eb",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        background: "#f9fafb",
      }}>
        {heatmapImage ? (
          <img
            src={heatmapImage}
            alt="Heatmap"
            style={{
              width: "100%",
              height: "100%",
              objectFit: "contain",
              display: "block",
            }}
            onLoad={() => console.log("Image loaded:", heatmapImage)}
            onError={(e) => console.error("Image error:", heatmapImage, e)}
          />
        ) : prediction === "Malaria Detected" ? (
          <p style={{fontSize: "0.9rem", color: "#9ca3af"}}>⏳ Generating...</p>
        ) : prediction === "No Malaria" ? (
          <p style={{fontSize: "0.9rem", color: "#10b981"}}>✅ No Heatmap</p>
        ) : (
          <p style={{fontSize: "0.9rem", color: "#d1d5db"}}>🔍 Waiting...</p>
        )}
      </div>
    </div>
  );
};

export default Heatmap;