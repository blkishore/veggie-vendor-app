import ImageGallery from "../components/ImageGallery.jsx";
import { useLanguage } from "../context/LanguageContext.jsx";

export default function VendorGalleryPage({ vendorId }) {
  const { t } = useLanguage();

  return (
    <div>
      <div className="section-header">
        <div>
          <h3>{t("gallery.heading")}</h3>
          <span className="small-note">{t("gallery.subheading")}</span>
        </div>
      </div>
      <ImageGallery vendorId={vendorId} />
    </div>
  );
}
