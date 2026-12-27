// Test-only client of the public Adobe XMP SDK. Inputs are read-only.
// The optional replacement packet goes to stdout, never to the input file.
#include <fstream>
#include <iostream>
#include <iterator>
#include <stdexcept>
#include <string>
#include <vector>
#define TXMP_STRING_TYPE std::string
#define XMP_INCLUDE_XMPFILES 0
#include "public/include/XMP.incl_cpp"
#include "public/include/XMP.hpp"

static void require(bool value, const char *field) {
    if (!value) throw std::runtime_error(field);
}

static SXMPMeta packet(const char *path) {
    std::ifstream file(path, std::ios::binary);
    std::string xml{std::istreambuf_iterator<char>(file), {}};
    require(!xml.empty(), "missing packet");
    return SXMPMeta(xml.data(), xml.size());
}

static void localized(const SXMPMeta &meta, const char *field, const char *language, const char *expected) {
    std::string lang, value;
    require(meta.GetLocalizedText(kXMP_NS_DC, field, "", language, &lang, &value, nullptr)
            && lang == language && value == expected, field);
}

static void verify(int argc, char **argv) {
    std::string value;
    if (argc == 3 && std::string(argv[1]) == "--delivery") {
        auto meta = packet(argv[2]);
        localized(meta, "title", "x-default", "Garden study");
        localized(meta, "description", "x-default", "Café & garden");
        localized(meta, "rights", "x-default", "© Studio Y");
        require(meta.GetProperty(kXMP_NS_Photoshop, "City", &value, nullptr) && value == "Lyon", "city");
        require(meta.CountArrayItems(kXMP_NS_DC, "creator") == 1 &&
                meta.GetArrayItem(kXMP_NS_DC, "creator", 1, &value, nullptr) && value == "Studio Y", "creator");
        require(meta.CountArrayItems(kXMP_NS_DC, "subject") == 2 &&
                meta.GetArrayItem(kXMP_NS_DC, "subject", 1, &value, nullptr) && value == "Garden" &&
                meta.GetArrayItem(kXMP_NS_DC, "subject", 2, &value, nullptr) && value == "Portrait", "keywords");
        require(!meta.DoesPropertyExist(kXMP_NS_XMP, "Rating") &&
                !meta.DoesPropertyExist(kXMP_NS_XMP, "Label") &&
                !meta.DoesPropertyExist(kXMP_NS_CameraRaw, "Exposure2012"), "private review fields");
        return;
    }
    if (argc == 3 && std::string(argv[1]) == "--without-mask") {
        auto meta = packet(argv[2]);
        meta.DeleteProperty(kXMP_NS_CameraRaw, "MaskGroupBasedCorrections");
        meta.SerializeToBuffer(&value);
        std::cout << value;
        return;
    }
    if (argc == 2) {
        auto meta = packet(argv[1]);
        require(meta.GetProperty(kXMP_NS_XMP, "Rating", &value, nullptr) && value == "4", "initial rating");
        meta.SetProperty_Int(kXMP_NS_XMP, "Rating", 5);
        // Simulate an external develop edit between IPTC preview and confirmation.
        meta.SetProperty(kXMP_NS_CameraRaw, "HasCrop", "True");
        meta.SetProperty(kXMP_NS_CameraRaw, "CropTop", "0");
        meta.SetProperty(kXMP_NS_CameraRaw, "CropLeft", "0.125");
        meta.SetProperty(kXMP_NS_CameraRaw, "CropRight", "1");
        meta.SetProperty(kXMP_NS_CameraRaw, "CropBottom", "1");
        meta.SetProperty(kXMP_NS_CameraRaw, "CropAngle", "-2");
        meta.SetProperty(kXMP_NS_CameraRaw, "HueAdjustmentBlue", "-15");
        meta.SetProperty(kXMP_NS_CameraRaw, "ParametricShadows", "-13");
        meta.SetProperty(kXMP_NS_CameraRaw, "ParametricDarks", "6");
        meta.SetProperty(kXMP_NS_CameraRaw, "ParametricLights", "8");
        meta.SetProperty(kXMP_NS_CameraRaw, "ParametricHighlights", "-16");
        meta.SetProperty(kXMP_NS_CameraRaw, "ParametricShadowSplit", "22");
        meta.SetProperty(kXMP_NS_CameraRaw, "ParametricMidtoneSplit", "52");
        meta.SetProperty(kXMP_NS_CameraRaw, "ParametricHighlightSplit", "81");
        meta.SetProperty(kXMP_NS_CameraRaw, "CameraProfile", "Camera Portrait");
        meta.SetProperty(kXMP_NS_CameraRaw, "CameraProfileDigest", "1234567890ABCDEF1234567890ABCDEF");
        meta.DeleteProperty(kXMP_NS_CameraRaw, "ToneCurvePV2012Blue");
        for (auto point : {"0, 0", "128, 134", "255, 255"})
            meta.AppendArrayItem(kXMP_NS_CameraRaw, "ToneCurvePV2012Blue", kXMP_PropArrayIsOrdered, point);
        meta.DeleteProperty(kXMP_NS_CameraRaw, "MaskGroupBasedCorrections");
        meta.AppendArrayItem(kXMP_NS_CameraRaw, "MaskGroupBasedCorrections", kXMP_PropArrayIsOrdered,
                             static_cast<XMP_StringPtr>(nullptr), kXMP_PropValueIsStruct);
        meta.SetStructField(kXMP_NS_CameraRaw, "MaskGroupBasedCorrections[1]",
                            kXMP_NS_CameraRaw, "LocalExposure2012", "0.25");
        meta.SerializeToBuffer(&value);
        std::cout << value;
        return;
    }
    require(argc == 4, "expected embedded JPEG, JPEG sidecar and RAW sidecar");
    auto jpeg = packet(argv[1]);
    localized(jpeg, "title", "fr", "Les mariés");
    localized(jpeg, "description", "es-MX", "Familia");
    localized(jpeg, "rights", "de", "Urheber");
    auto side = packet(argv[2]);
    require(side.GetProperty(kXMP_NS_Photoshop, "City", &value, nullptr) && value == "Lyon", "city");
    for (auto field : {"title", "description", "rights"})
        require(!side.DoesPropertyExist(kXMP_NS_DC, field), field);
    auto raw = packet(argv[3]);
    localized(raw, "title", "x-default", "Prior");
    localized(raw, "description", "x-default", "Café & Niños");
    require(raw.GetProperty(kXMP_NS_XMP, "Rating", &value, nullptr) && value == "5", "rating");
    require(raw.GetProperty(kXMP_NS_CameraRaw, "Exposure2012", &value, nullptr)
            && std::stod(value) == 0.73, "exposure");
    auto field = [&](const char *key, const char *expected) {
        require(raw.GetProperty(kXMP_NS_CameraRaw, key, &value, nullptr) && value == expected, key);
    };
    field("HasCrop", "True");
    field("CropTop", "0");
    field("CropLeft", "0.125");
    field("CropRight", "1");
    field("CropBottom", "1");
    field("CropAngle", "-2");
    field("HueAdjustmentBlue", "-15");
    field("ParametricShadows", "-13");
    field("ParametricDarks", "6");
    field("ParametricLights", "8");
    field("ParametricHighlights", "-16");
    field("ParametricShadowSplit", "22");
    field("ParametricMidtoneSplit", "52");
    field("ParametricHighlightSplit", "81");
    field("CameraProfile", "Camera Portrait");
    field("CameraProfileDigest", "1234567890ABCDEF1234567890ABCDEF");
    require(raw.CountArrayItems(kXMP_NS_CameraRaw, "ToneCurvePV2012Blue") == 3, "blue curve count");
    int index = 0;
    for (auto point : {"0, 0", "128, 134", "255, 255"})
        require(raw.GetArrayItem(kXMP_NS_CameraRaw, "ToneCurvePV2012Blue", ++index, &value, nullptr)
                && value == point, "blue curve point");
    require(raw.CountArrayItems(kXMP_NS_CameraRaw, "MaskGroupBasedCorrections") == 1, "mask count");
    require(raw.GetStructField(kXMP_NS_CameraRaw, "MaskGroupBasedCorrections[1]",
                               kXMP_NS_CameraRaw, "LocalExposure2012", &value, nullptr)
            && value == "0.25", "local exposure");
    require(raw.CountArrayItems(kXMP_NS_DC, "subject") == 2, "keyword count");
    for (int i = 1; i <= 2; ++i)
        require(raw.GetArrayItem(kXMP_NS_DC, "subject", i, &value, nullptr)
                && value == (i == 1 ? "Group" : "Family"), "keyword");
}

int main(int argc, char **argv) {
    try {
        require(SXMPMeta::Initialize(), "XMP initialization");
        verify(argc, argv);
        SXMPMeta::Terminate();
        return 0;
    } catch (const XMP_Error &error) {
        std::cerr << error.GetErrMsg() << '\n';
    } catch (const std::exception &error) {
        std::cerr << error.what() << '\n';
    }
    return 1;
}
