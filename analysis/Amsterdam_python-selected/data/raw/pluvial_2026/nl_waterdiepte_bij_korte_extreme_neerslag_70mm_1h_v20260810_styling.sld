<?xml version="1.0" encoding="UTF-8"?>
<StyledLayerDescriptor xmlns="http://www.opengis.net/sld" xmlns:ogc="http://www.opengis.net/ogc" version="1.0.0" xmlns:gml="http://www.opengis.net/gml" xmlns:sld="http://www.opengis.net/sld">
  <UserLayer>
    <sld:LayerFeatureConstraints>
      <sld:FeatureTypeConstraint/>
    </sld:LayerFeatureConstraints>
    <sld:UserStyle>
      <sld:Name>70mm_1h_1358</sld:Name>
      <sld:FeatureTypeStyle>
        <sld:Rule>
          <sld:RasterSymbolizer>
            <sld:ChannelSelection>
              <sld:GrayChannel>
                <sld:SourceChannelName>1</sld:SourceChannelName>
              </sld:GrayChannel>
            </sld:ChannelSelection>
            <sld:ColorMap type="intervals">
              <sld:ColorMapEntry label="Geen hinderlijke waterdiepte" quantity="0" color="#ffffff"/>
              <sld:ColorMapEntry label="2 - 10 cm" quantity="0.10000000000000001" color="#b6edf0"/>
              <sld:ColorMapEntry label="10 - 15 cm" quantity="0.14999999999999999" color="#74b4e8"/>
              <sld:ColorMapEntry label="15 - 20 cm" quantity="0.20000000000000001" color="#1f83e0"/>
              <sld:ColorMapEntry label="20 - 30 cm" quantity="0.29999999999999999" color="#1d44b8"/>
              <sld:ColorMapEntry label="Meer dan 30 cm" quantity="inf" color="#002673"/>
            </sld:ColorMap>
          </sld:RasterSymbolizer>
        </sld:Rule>
      </sld:FeatureTypeStyle>
    </sld:UserStyle>
  </UserLayer>
</StyledLayerDescriptor>
