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
    if (argc == 2) {
        auto meta = packet(argv[1]);
        require(meta.GetProperty(kXMP_NS_XMP, "Rating", &value, nullptr) && value == "4", "initial rating");
        meta.SetProperty_Int(kXMP_NS_XMP, "Rating", 5);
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
